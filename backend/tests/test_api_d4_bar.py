"""BAR ACCEPTANCE THROUGH HTTP (Day 4: scenario D and the bank part of scenario A).

On a freshly seeded database, through the API only, with the demo actors of the Day 4 plan table:
the A/B/C walk of Day 3 (payment PAY-UK-3310, payment PAY-UK-3312, receipt of INV-UK-1195), the
opening balances of H (richard.ashworth prepares, alison.crowther approves and posts), L1 L2 L3 L8
L9 from H and the G-J2 stand-in from G as manual journals (james.holloway prepares,
richard.ashworth approves and posts), then the statement of scenario D as CSV built from the YAML:
preview, import (harriet.lowe), start the reconciliation, confirm the two proposals with the YAML
reasons, propose both adjustments, approve them (richard.ashworth), submit and sign off.

Every figure, identifier, date, reason and journal line is read from the frozen bar YAML
(docs/financial-rules/bar/scenario-{A,D,G,H}.yaml) at run time; nothing is copied into this file.
Only the mapping from a YAML figure label to the response field is written here, and a test checks
that every YAML row is mapped.

Note: the YAML says the manual matches were confirmed "on 2026-10-31"; the API stamps its own
clock time, so only the user and the reason are asserted.
"""

import re

import api_factories
import bar_journeys
import pytest
from bar_journeys import A, B, C, D, G, api, call, journals_of, labels

d3_template = api_factories.d3_template
d4_recon_template = api_factories.d4_recon_template
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_env = api_factories.d4_recon_env

# figure label (start of the YAML text) -> (count field, minor field) of `Reconciliation.figures`
FIGURE_FIELDS = {
    "Statement rows imported": ("statement_rows_imported", None),
    "Duplicate rows excluded": ("duplicate_rows_excluded", None),
    "Statement closing balance": (None, "statement_closing_balance_minor"),
    "Ledger balance before adjustments": (None, "ledger_balance_before_adjustments_minor"),
    "Unadjusted difference": (None, "unadjusted_difference_minor"),
    "Auto-matched pairs": ("auto_matched_pairs", None),
    "Reference-mismatch exceptions": ("reference_mismatch_count", None),
    "Bank fees": ("bank_fee_rows", "bank_fees_minor"),
    "Unmatched bank items to suspense": ("unmatched_bank_rows", "unmatched_bank_minor"),
    "Unpresented payments": ("unpresented_payment_count", "unpresented_payments_minor"),
    "Deposits in transit": ("deposit_in_transit_count", "deposits_in_transit_minor"),
    "Adjusted ledger balance": (None, "adjusted_ledger_balance_minor"),
    "Reconciled bank balance": (None, "reconciled_bank_balance_minor"),
    "Unreconciled difference": (None, "unreconciled_difference_minor"),
}
# The figures that exist before any adjustment is posted.
BEFORE_ADJUSTMENTS = {
    "Statement rows imported",
    "Duplicate rows excluded",
    "Statement closing balance",
    "Ledger balance before adjustments",
    "Unadjusted difference",
    "Auto-matched pairs",
    "Reference-mismatch exceptions",
    "Bank fees",
    "Unmatched bank items to suspense",
    "Unpresented payments",
    "Deposits in transit",
}


def expected() -> dict:
    return D["expected"]


def count_of(text: str) -> int:
    return int(re.match(r"\d+", text).group())


def assert_figures(figures: dict, only: set[str] | None = None) -> None:
    covered = set()
    for row in expected()["figures"]:
        (key,) = [k for k in FIGURE_FIELDS if row["figure"].startswith(k)]
        covered.add(key)
        if only is not None and key not in only:
            continue
        count_field, minor_field = FIGURE_FIELDS[key]
        if count_field:
            assert figures[count_field] == count_of(row["value"]), row["figure"]
        if minor_field:
            assert row["minor"] is not None
            assert figures[minor_field] == row["minor"], row["figure"]
    assert covered == set(FIGURE_FIELDS)  # nothing in the YAML is unmapped, nothing unused


def pairs(rec: dict, rule: str, status: str = "active") -> set[tuple[int, int]]:
    result = set()
    for match in rec["matches"]:
        if match["rule"] == rule and match["status"] == status:
            (bank_id,) = match["bank_transaction_ids"]
            (entry_id,) = match["ledger_entry_ids"]
            result.add((bank_id, entry_id))
    return result


def exceptions_of(rec: dict, exception_type: str) -> list[dict]:
    return [e for e in rec["exceptions"] if e["exception_type"] == exception_type]


@pytest.fixture(scope="module")
def run(d3_template, tmp_path_factory):
    """The whole of scenario D through the API, once; the tests read the recorded responses."""
    env = api_factories.open_env(d3_template, tmp_path_factory.mktemp("d4bar"))
    ctx = bar_journeys.walk_abc(env)
    bar_journeys.post_ledger_side(ctx)
    bar_journeys.find_bank_account(ctx)
    ctx["ap_preview"] = call(
        ctx, "sophie.hartley", "POST", "/bank-statements/preview", bar_journeys.statement_body(ctx)
    )
    ctx["ap_import"] = call(
        ctx, "sophie.hartley", "POST", "/bank-statements", bar_journeys.statement_body(ctx)
    )
    ctx["unbalanced"] = call(
        ctx,
        "harriet.lowe",
        "POST",
        "/bank-statements/preview",
        bar_journeys.statement_body(ctx, closing_balance="1.00"),
    )
    bar_journeys.import_bar_statement(ctx)
    ctx["reimport"] = call(
        ctx, "harriet.lowe", "POST", "/bank-statements", bar_journeys.statement_body(ctx)
    )
    ctx["preview_again"] = api(
        ctx,
        "harriet.lowe",
        "POST",
        "/bank-statements/preview",
        bar_journeys.statement_body(ctx),
    )
    ctx["statement_get"] = api(
        ctx, "harriet.lowe", "GET", f"/bank-statements/{ctx['statement']['id']}"
    )
    bar_journeys.start_bar_reconciliation(ctx)
    rec0 = ctx["rec0"]
    ctx["labels"] = labels(rec0)
    rid = rec0["id"]
    ctx["rec0_richard"] = api(ctx, "richard.ashworth", "GET", f"/reconciliations/{rid}")
    proposal_id = exceptions_of(rec0, "reference_mismatch")[0]["id"]
    ctx["richard_confirm"] = call(
        ctx,
        "richard.ashworth",
        "POST",
        f"/reconciliations/{rid}/exceptions/{proposal_id}/confirm",
        {"reason": "not allowed to decide"},
    )
    ctx["submit_blocked"] = call(ctx, "harriet.lowe", "POST", f"/reconciliations/{rid}/submit")

    # the two proposals confirmed by the reconciler with the YAML reasons
    spec = D["inputs"]["manual_matches"]
    rec = rec0
    for wanted in spec["matches"]:
        bank_id, entry_id = (
            ctx["labels"][wanted["statement_row"]],
            ctx["labels"][wanted["ledger_id"]],
        )
        (proposal,) = [
            e
            for e in exceptions_of(rec, "reference_mismatch")
            if (e["bank_transaction_id"], e["ledger_entry_id"]) == (bank_id, entry_id)
            and e["status"] == "open"
        ]
        rec = api(
            ctx,
            "harriet.lowe",
            "POST",
            f"/reconciliations/{rid}/exceptions/{proposal['id']}/confirm",
            {"reason": wanted["reason"]},
        )
    ctx["rec_confirmed"] = rec

    # the two adjustments proposed by the reconciler, approved by the Financial Controller
    ctx["rec_charges"] = api(
        ctx,
        "harriet.lowe",
        "POST",
        f"/reconciliations/{rid}/adjustments",
        {"kind": "bank_charges"},
        201,
    )
    ctx["rec_proposed"] = api(
        ctx,
        "harriet.lowe",
        "POST",
        f"/reconciliations/{rid}/adjustments",
        {"kind": "suspense"},
        201,
    )
    ctx["queue_before_approval"] = api(
        ctx, "richard.ashworth", "GET", "/approvals", company_id=ctx["company"]
    )
    ctx["queue_harriet"] = api(ctx, "harriet.lowe", "GET", "/approvals", company_id=ctx["company"])
    first = ctx["rec_proposed"]["adjustments"][0]["id"]
    ctx["harriet_approve"] = call(
        ctx, "harriet.lowe", "POST", f"/reconciliations/{rid}/adjustments/{first}/approve"
    )
    for adjustment in ctx["rec_proposed"]["adjustments"]:
        rec = api(
            ctx,
            "richard.ashworth",
            "POST",
            f"/reconciliations/{rid}/adjustments/{adjustment['id']}/approve",
        )
    ctx["rec_adjusted"] = rec
    ctx["rec_adjusted_harriet"] = api(ctx, "harriet.lowe", "GET", f"/reconciliations/{rid}")

    # submit by the preparer, sign-off by a second user
    ctx["rec_submitted"] = api(ctx, "harriet.lowe", "POST", f"/reconciliations/{rid}/submit")
    ctx["harriet_signoff"] = call(ctx, "harriet.lowe", "POST", f"/reconciliations/{rid}/sign-off")
    ctx["queue_signoff"] = api(
        ctx, "richard.ashworth", "GET", "/approvals", company_id=ctx["company"]
    )
    ctx["rec_closed"] = api(ctx, "richard.ashworth", "POST", f"/reconciliations/{rid}/sign-off")
    ctx["rec_closed_harriet"] = api(ctx, "harriet.lowe", "GET", f"/reconciliations/{rid}")
    ctx["after_close_match"] = call(
        ctx,
        "harriet.lowe",
        "POST",
        f"/reconciliations/{rid}/manual-matches",
        {"bank_transaction_ids": [1], "ledger_entry_ids": [1], "reason": "too late"},
    )
    yield ctx
    api_factories.close_env(env)


def journal(run, journal_id: int) -> dict:
    return api(run, "richard.ashworth", "GET", f"/journals/{journal_id}")


def assert_bank_journal(run, actual: dict, spec: dict) -> None:
    """A posted bank adjustment journal against D-J1 / D-J2: every line, the totals, the GL date."""
    env = run["env"]
    assert actual["gl_date"] == spec["gl_date"]
    assert actual["status"] == spec["status"].lower() == "posted"
    assert actual["currency_code"] == D["functional_currency"]
    assert actual["total_debit_minor"] == spec["totals"]["dr_functional_minor"]
    assert actual["total_credit_minor"] == spec["totals"]["cr_functional_minor"]
    assert actual["imbalance_minor"] == 0
    assert actual["prepared_by"]["id"] == env.user_ids["harriet.lowe"]
    assert actual["approved_by"]["id"] == env.user_ids["richard.ashworth"]
    assert actual["posted_by"]["id"] == env.user_ids["richard.ashworth"]
    assert actual["approved_by"]["id"] != actual["prepared_by"]["id"]
    assert actual["journal_number"].startswith("BK-UK-2026-10-")
    assert len(actual["lines"]) == len(spec["lines"])
    for got, want in zip(actual["lines"], spec["lines"], strict=True):
        assert got["line_number"] == want["line"]
        assert got["account"]["code"] == want["account"]
        assert got["side"] == want["side"]
        assert got["currency_code"] == want["txn_currency"]
        assert got["transaction_amount_minor"] == want["txn_amount_minor"]
        assert got["exchange_rate"] == want["rate"]
        assert got["functional_amount_minor"] == want["functional_amount_minor"]
        assert got["bank_ref"] == want["dimensions"]["bank_ref"]


# --- the A/B/C walk and the ledger side ------------------------------------------------------


def test_the_abc_walk_posted_the_three_bank_lines_dated_as_the_bar(run):
    payments = {
        run["a_batch"]["payments"][0]["payment_number"]: "A",
        run["b_batch"]["payments"][0]["payment_number"]: "B",
    }
    assert payments == {
        A["inputs"]["payment"]["id"]: "A",
        B["inputs"]["payment"]["id"]: "B",
    }
    assert A["inputs"]["payment"]["id"] == "PAY-UK-3310"
    assert B["inputs"]["payment"]["id"] == "PAY-UK-3312"
    assert C["inputs"]["invoice"]["id"] == "INV-UK-1195"
    assert run["c_receipt"]["status"] == "approved"


def test_the_opening_balances_are_prepared_by_the_fc_and_posted_by_the_fd(run):
    env = run["env"]
    opening = run["opening"]
    assert opening["source"] == "opening_balance"
    assert opening["status"] == "posted"
    assert opening["gl_date"] == bar_journeys.H["inputs"]["opening_trial_balance"]["date"]
    assert opening["prepared_by"]["id"] == env.user_ids["richard.ashworth"]
    assert opening["approved_by"]["id"] == env.user_ids["alison.crowther"]
    assert opening["posted_by"]["id"] == env.user_ids["alison.crowther"]
    totals = bar_journeys.H["inputs"]["opening_trial_balance"]["totals"]
    assert opening["total_debit_minor"] == totals["dr_minor"]
    assert opening["total_credit_minor"] == totals["cr_minor"]
    assert opening["journal_number"].startswith("OB-UK-")
    eur = [line for line in opening["lines"] if line["currency_code"] == "EUR"]
    assert len(eur) == 1 and eur[0]["account"]["code"] == "1020"
    assert eur[0]["exchange_rate"] == "0.8600" and eur[0]["functional_amount_minor"] == 21500000


def test_the_opening_balance_journal_waits_in_the_fds_queue_not_the_preparers(run):
    waiting = [
        i for i in run["opening_queue_alison"]["items"] if i["type"] == "opening_balance_journal"
    ]
    assert [(i["id"], i["action"]) for i in waiting] == [(run["opening_draft"]["id"], "approve")]
    assert waiting[0]["amount_minor"] == run["opening_draft"]["total_debit_minor"]
    assert not [
        i for i in run["opening_queue_richard"]["items"] if i["type"] == "opening_balance_journal"
    ]
    assert run["opening_self_approve"].status_code == 403


def test_the_l_journals_and_the_g_j2_stand_in_are_posted_manual_journals(run):
    env = run["env"]
    h_journals = journals_of(bar_journeys.H)
    refs = bar_journeys.d_lines()
    for label, posted in run["l_journals"].items():
        assert posted["status"] == "posted" and posted["source"] == "manual"
        assert posted["reference"] == refs[label]["reference"]
        assert posted["gl_date"] == h_journals[label]["gl_date"]
        assert posted["total_debit_minor"] == h_journals[label]["totals"]["dr_functional_minor"]
        assert posted["prepared_by"]["id"] == env.user_ids["james.holloway"]
        assert posted["approved_by"]["id"] == env.user_ids["richard.ashworth"]
    g_j2 = journals_of(G)["G-J2"]
    stand_in = run["g_j2"]
    assert stand_in["reference"] == refs["L5"]["reference"] == "PAYROLL-UK-2026-10"
    assert stand_in["gl_date"] == g_j2["gl_date"]
    assert [
        (ln["account"]["code"], ln["side"], ln["transaction_amount_minor"])
        for ln in stand_in["lines"]
    ] == [(ln["account"], ln["side"], ln["txn_amount_minor"]) for ln in g_j2["lines"]]


# --- preview and import ----------------------------------------------------------------------


def test_the_preview_shows_eleven_rows_the_duplicate_and_the_balance_check(run):
    preview = run["preview"]
    statement = D["inputs"]["statement"]
    assert preview["row_count"] == len(statement["rows"]) == 11
    assert preview["duplicate_count"] == len(expected()["duplicates_excluded"]) == 1
    assert preview["error_count"] == 0 and preview["already_imported"] is False
    assert preview["currency_code"] == D["functional_currency"]
    duplicates = [r for r in preview["rows"] if r["is_duplicate"]]
    (spec,) = expected()["duplicates_excluded"]
    assert [(r["bank_txn_id"], r["row_number"]) for r in duplicates] == [(spec["bank_txn_id"], 3)]
    assert duplicates[0]["duplicate_of_row_number"] == 2
    for shown, wanted in zip(preview["rows"], statement["rows"], strict=True):
        assert (shown["bank_txn_id"], shown["txn_date"], shown["amount_minor"]) == (
            wanted["bank_txn_id"],
            wanted["date"],
            wanted["amount_minor"],
        )
        assert shown["reference"] == wanted["reference"] and shown["errors"] == []
    check = preview["balance_check"]
    opening = D["inputs"]["opening_balances"]["bank_statement_balance_minor"]
    assert check["agrees"] is True and check["difference_minor"] == 0
    assert check["opening_balance_minor"] == opening
    assert check["closing_balance_minor"] == check["computed_closing_minor"]
    assert check["closing_balance_minor"] == statement["stated_closing_balance_minor"]
    assert check["rows_counted"] == 10
    assert check["rows_net_minor"] == statement["stated_closing_balance_minor"] - opening


def test_import_stores_all_rows_marks_the_duplicate_and_offers_the_reconciliation(run):
    statement = run["statement"]
    rows = statement["rows"]
    assert statement["rows_imported"] == len(rows) == 11
    assert statement["duplicates_excluded"] == 1
    assert statement["imported_by"]["id"] == run["env"].user_ids["harriet.lowe"]
    assert (
        statement["closing_balance_minor"]
        == D["inputs"]["statement"]["stated_closing_balance_minor"]
    )
    assert [r["status"] for r in rows].count("duplicate") == 1
    assert next(r for r in rows if r["row_number"] == 3)["status"] == "duplicate"
    assert statement["allowed_actions"] == ["start_reconciliation"]
    assert statement["reconciliation"] is None


def test_the_same_file_twice_and_an_unbalanced_file_are_refused(run):
    assert run["reimport"].status_code == 409
    assert run["reimport"].json()["detail"]["code"] == "statement_already_imported"
    assert run["preview_again"]["already_imported"] is True
    assert run["unbalanced"].status_code == 200
    unbalanced = run["unbalanced"].json()
    assert unbalanced["balance_check"]["agrees"] is False
    assert unbalanced["balance_check"]["difference_minor"] != 0


def test_an_ap_officer_cannot_preview_or_import_a_statement(run):
    for response in (run["ap_preview"], run["ap_import"]):
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "forbidden"
    refreshed = run["statement_get"]
    assert refreshed["id"] == run["statement"]["id"]


# --- matching, exceptions and the proposals --------------------------------------------------


def test_matching_finds_the_five_auto_pairs_the_duplicate_and_the_two_proposals(run):
    rec = run["rec0"]
    ids = run["labels"]
    assert rec["status"] == "in_progress"
    assert re.fullmatch(r"REC-UK-2026-\d{4}", rec["session_number"])
    assert pairs(rec, "R1") == {(ids[s], ids[ledger]) for s, ledger in expected()["auto_matches"]}
    assert len(expected()["auto_matches"]) == 5
    (duplicate,) = exceptions_of(rec, "duplicate_import")
    (spec,) = expected()["duplicates_excluded"]
    assert duplicate["bank_transaction_id"] == ids[spec["statement_row"]]
    assert duplicate["status"] == "excluded" and duplicate["rule"] == "R0"
    row = next(r for r in rec["rows"] if r["id"] == ids[spec["statement_row"]])
    assert row["status"] == "duplicate" and row["duplicate_of_id"] == ids["S02"]
    proposals = {
        (e["bank_transaction_id"], e["ledger_entry_id"])
        for e in exceptions_of(rec, "reference_mismatch")
    }
    assert proposals == {
        (ids[m["statement_row"]], ids[m["ledger_id"]]) for m in expected()["reference_mismatches"]
    }
    for exception in exceptions_of(rec, "reference_mismatch"):
        assert exception["status"] == "open" and exception["rule"] == "R2"
        assert exception["allowed_actions"] == ["confirm", "reject"]
    # a proposal is never a match
    assert not pairs(rec, "R2_confirmed") and not pairs(rec, "manual")


def test_fees_unmatched_bank_unpresented_and_in_transit_are_raised_as_the_bar_says(run):
    rec = run["rec0"]
    ids = run["labels"]
    fees = {(e["bank_transaction_id"], e["amount_minor"]) for e in exceptions_of(rec, "bank_fee")}
    assert fees == {(ids[f["statement_row"]], f["amount_minor"]) for f in expected()["bank_fees"]}
    unmatched = {
        (e["bank_transaction_id"], e["amount_minor"]) for e in exceptions_of(rec, "unmatched_bank")
    }
    assert unmatched == {
        (ids[u["statement_row"]], u["amount_minor"]) for u in expected()["unmatched_bank"]
    }
    unpresented = exceptions_of(rec, "unpresented_payment")
    assert {(e["ledger_entry_id"], e["amount_minor"]) for e in unpresented} == {
        (ids[p["ledger_id"]], p["amount_minor"]) for p in expected()["unpresented_payments"]
    }
    transit = exceptions_of(rec, "deposit_in_transit")
    assert {(e["ledger_entry_id"], e["amount_minor"]) for e in transit} == {
        (ids[d["ledger_id"]], d["amount_minor"]) for d in expected()["deposits_in_transit"]
    }
    assert all(e["status"] == "timing" for e in unpresented + transit)
    assert all(
        e["status"] == "open"
        for e in exceptions_of(rec, "bank_fee") + exceptions_of(rec, "unmatched_bank")
    )


def test_the_figures_before_any_adjustment_equal_the_bar(run):
    figures = run["rec0"]["figures"]
    assert figures["is_snapshot"] is False and figures["currency_code"] == "GBP"
    assert_figures(figures, BEFORE_ADJUSTMENTS)
    assert figures["adjustments_minor"] == 0
    assert (
        run["rec0"]["unreconciled_difference_minor"]
        == figures["unreconciled_difference_minor"]
        != 0
    )


def test_a_bt_1005_is_matched_to_pay_uk_3310_with_difference_zero_and_the_bank_ref(run):
    line = A["inputs"]["bank_statement_line"]
    figure = A["expected"]["figures"]["bank_reconciliation_bt_1005"]
    rec = run["rec0"]
    row = next(r for r in rec["rows"] if r["bank_txn_id"] == line["id"])
    (match,) = [m for m in rec["matches"] if row["id"] in m["bank_transaction_ids"]]
    assert match["rule"] == "R1" and match["status"] == "active"
    (entry_id,) = match["ledger_entry_ids"]
    shown = next(ln for ln in rec["ledger_lines"] if ln["ledger_entry_id"] == entry_id)
    assert row["amount_minor"] - shown["amount_minor"] == figure["difference_minor"] == 0
    assert row["amount_minor"] == line["amount_minor"]
    assert (
        A["inputs"]["payment"]["id"]
        in (shown["reference"] or "") + shown["source_document"]["number"]
    )
    assert shown["bank_ref"] == line["id"]
    assert shown["source_document"]["type"] == "supplier_payment"


def test_the_workspace_actions_follow_role_and_blocking_reasons(run):
    rec0 = run["rec0"]
    assert rec0["allowed_actions"] == [
        "run_matching",
        "manual_match",
        "decide_proposal",
        "propose_adjustment",
    ]
    assert run["rec0_richard"]["allowed_actions"] == []
    assert all(e["allowed_actions"] == [] for e in run["rec0_richard"]["exceptions"])
    assert run["richard_confirm"].status_code == 403
    assert run["richard_confirm"].json()["detail"]["code"] == "forbidden"


def test_submit_is_refused_while_proposals_fees_and_suspense_are_open(run):
    response = run["submit_blocked"]
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "reconciliation_blocked"
    reasons = {r["code"]: r for r in detail["reasons"]}
    assert {
        "unreconciled_difference",
        "open_reference_mismatch",
        "open_bank_fee",
        "open_unmatched_bank",
    } <= set(reasons)
    assert reasons["open_reference_mismatch"]["count"] == len(expected()["reference_mismatches"])
    assert reasons["open_bank_fee"]["count"] == len(expected()["bank_fees"])
    assert reasons["open_unmatched_bank"]["count"] == len(expected()["unmatched_bank"])
    assert reasons["unreconciled_difference"]["difference_minor"] != 0


def test_the_two_proposals_are_confirmed_by_the_reconciler_with_the_yaml_reasons(run):
    rec = run["rec_confirmed"]
    ids = run["labels"]
    spec = D["inputs"]["manual_matches"]
    assert spec["confirmed_by"] == "reconciler"
    confirmed = [m for m in rec["matches"] if m["rule"] == "R2_confirmed"]
    assert len(confirmed) == len(spec["matches"]) == 2
    by_pair = {(m["bank_transaction_ids"][0], m["ledger_entry_ids"][0]): m for m in confirmed}
    for wanted in spec["matches"]:
        match = by_pair[(ids[wanted["statement_row"]], ids[wanted["ledger_id"]])]
        assert match["match_type"] == "manual" and match["status"] == "active"
        assert match["reason"] == wanted["reason"]
        assert match["created_by"]["id"] == run["env"].user_ids["harriet.lowe"]
        assert match["allowed_actions"] == ["reverse"]
    for item in expected()["reference_mismatches"]:
        assert item["manually_matched"] is True
        (proposal,) = [
            e
            for e in exceptions_of(rec, "reference_mismatch")
            if e["bank_transaction_id"] == ids[item["statement_row"]]
        ]
        assert proposal["status"] == "resolved" and proposal["match_id"] is not None
        assert proposal["resolved_by"]["id"] == run["env"].user_ids["harriet.lowe"]
        assert proposal["allowed_actions"] == []


# --- adjustments: D-J1 and D-J2 --------------------------------------------------------------


def test_the_adjustments_are_prepared_by_the_reconciler_and_shown_before_they_post(run):
    pending = {a["kind"]: a for a in run["rec_proposed"]["adjustments"]}
    assert set(pending) == {"bank_charges", "suspense"}
    for kind, journal_id in (("bank_charges", "D-J1"), ("suspense", "D-J2")):
        adjustment = pending[kind]
        spec = journals_of(D)[journal_id]
        assert adjustment["status"] == "pending_approval" and adjustment["journal"] is None
        assert adjustment["prepared_by"]["id"] == run["env"].user_ids["harriet.lowe"]
        assert adjustment["total_minor"] == spec["totals"]["dr_functional_minor"]
        assert adjustment["gl_date"] == spec["gl_date"]
        assert [
            (
                ln["line_number"],
                ln["account"]["code"],
                ln["side"],
                ln["amount_minor"],
                ln["bank_ref"],
            )
            for ln in adjustment["lines"]
        ] == [
            (
                ln["line"],
                ln["account"],
                ln["side"],
                ln["txn_amount_minor"],
                ln["dimensions"]["bank_ref"],
            )
            for ln in spec["lines"]
        ]
    assert run["rec_charges"]["adjustments"][0]["kind"] == "bank_charges"


def test_the_preparer_cannot_approve_and_the_approver_sees_one_queue_item(run):
    assert run["harriet_approve"].status_code == 403
    assert run["harriet_approve"].json()["detail"]["code"] == "forbidden"
    items = [i for i in run["queue_before_approval"]["items"] if i["type"] == "bank_adjustment"]
    rec = run["rec_proposed"]
    assert [(i["id"], i["number"], i["action"]) for i in items] == [
        (rec["id"], rec["session_number"], "approve")
    ]
    total = sum(a["total_minor"] for a in rec["adjustments"])
    assert items[0]["amount_minor"] == total and items[0]["currency_code"] == "GBP"
    assert not [i for i in run["queue_harriet"]["items"] if i["type"] == "bank_adjustment"]
    harriet_view = {a["kind"]: a for a in rec["adjustments"]}
    assert all(a["allowed_actions"] == [] for a in harriet_view.values())  # response is harriet's


def test_d_j1_is_posted_line_by_line(run):
    adjustment = next(a for a in run["rec_adjusted"]["adjustments"] if a["kind"] == "bank_charges")
    assert adjustment["status"] == "posted"
    assert adjustment["approved_by"]["id"] == run["env"].user_ids["richard.ashworth"]
    posted = journal(run, adjustment["journal"]["id"])
    assert posted["source"] == "bank_charges"
    assert_bank_journal(run, posted, journals_of(D)["D-J1"])


def test_d_j2_is_posted_line_by_line_and_opens_the_suspense_item(run):
    adjustment = next(a for a in run["rec_adjusted"]["adjustments"] if a["kind"] == "suspense")
    assert adjustment["status"] == "posted"
    posted = journal(run, adjustment["journal"]["id"])
    assert posted["source"] == "bank_suspense"
    assert_bank_journal(run, posted, journals_of(D)["D-J2"])
    (spec,) = expected()["unmatched_bank"]
    items = api(run, "harriet.lowe", "GET", "/suspense-items", company_id=run["company"])
    assert items["total"] == 1
    (item,) = items["items"]
    assert item["bank_transaction"]["bank_txn_id"] == spec["bank_txn_id"]
    assert item["amount_minor"] == spec["amount_minor"] and item["status"] == "open"
    assert item["opened_on"] == journals_of(D)[spec["journal"]]["gl_date"]
    assert item["journal"]["id"] == posted["id"]
    assert item["session"]["id"] == run["rec_adjusted"]["id"]
    assert item["age_days"] == 16  # 2026-10-31 to the demo date 2026-11-16
    assert item["allowed_actions"] == ["prepare_clearance"]


def test_the_adjustment_matches_tie_each_fee_and_suspense_row_to_its_journal_line(run):
    rec = run["rec_adjusted"]
    ids = run["labels"]
    wanted = {
        r["statement_row"]: r["journal"]
        for r in expected()["bank_fees"] + expected()["unmatched_bank"]
    }
    matches = pairs(rec, "adjustment")
    assert len(matches) == len(wanted) == 3
    by_bank = dict(matches)
    for label in wanted:
        assert ids[label] in by_bank
    for exception in exceptions_of(rec, "bank_fee") + exceptions_of(rec, "unmatched_bank"):
        assert exception["status"] == "resolved" and exception["adjustment_id"] is not None
        assert exception["match_id"] is not None
    for match in rec["matches"]:
        if match["match_type"] == "adjustment":
            assert match["allowed_actions"] == []


# --- sign-off and the 14 figures ------------------------------------------------------------


def test_submit_and_sign_off_need_two_different_people(run):
    env = run["env"]
    assert run["rec_adjusted"]["allowed_actions"] == []  # richard prepares nothing
    assert "submit" in run["rec_adjusted_harriet"]["allowed_actions"]
    submitted = run["rec_submitted"]
    assert submitted["status"] == "pending_signoff"
    assert submitted["submitted_by"]["id"] == env.user_ids["harriet.lowe"]
    assert run["harriet_signoff"].status_code == 403
    assert run["harriet_signoff"].json()["detail"]["code"] == "forbidden"
    items = [i for i in run["queue_signoff"]["items"] if i["type"] == "reconciliation_signoff"]
    assert [(i["id"], i["action"]) for i in items] == [(submitted["id"], "sign_off")]
    closed = run["rec_closed"]
    assert closed["status"] == "closed"
    assert closed["prepared_by"]["id"] == env.user_ids["harriet.lowe"]
    assert closed["submitted_by"]["id"] == env.user_ids["harriet.lowe"]
    assert closed["signed_off_by"]["id"] == env.user_ids["richard.ashworth"]
    assert closed["signed_off_at"] is not None


def test_every_row_of_the_bars_figures_is_on_the_closed_reconciliation(run):
    closed = run["rec_closed"]
    rows = expected()["figures"]
    assert len(rows) == 14
    assert closed["figures"]["is_snapshot"] is True
    assert_figures(closed["figures"])
    figures = closed["figures"]
    assert figures["unreconciled_difference_minor"] == 0 == closed["unreconciled_difference_minor"]
    assert figures["adjusted_ledger_balance_minor"] == figures["reconciled_bank_balance_minor"]
    assert figures["adjustments_minor"] == (
        figures["adjusted_ledger_balance_minor"]
        - figures["ledger_balance_before_adjustments_minor"]
    )
    assert closed["open_exceptions"] == 0
    # the closed record answers the same for everyone and nobody has an action on it
    assert run["rec_closed_harriet"]["figures"] == figures
    assert closed["allowed_actions"] == [] == run["rec_closed_harriet"]["allowed_actions"]


def test_the_closed_reconciliation_is_immutable_through_the_api(run):
    response = run["after_close_match"]
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "invalid_status"
    closed = run["rec_closed"]
    assert all(m["allowed_actions"] == [] for m in closed["matches"])
    assert all(a["allowed_actions"] == [] for a in closed["adjustments"])
    assert all(e["allowed_actions"] == [] for e in closed["exceptions"])
    timing = [e for e in closed["exceptions"] if e["status"] == "timing"]
    assert len(timing) == len(expected()["unpresented_payments"]) + len(
        expected()["deposits_in_transit"]
    )


def test_the_adjusted_ledger_balance_is_the_ledger_and_the_bank_account_shows_it(run):
    adjusted = next(f for f in expected()["figures"] if f["figure"].startswith("Adjusted ledger"))
    accounts = api(run, "harriet.lowe", "GET", "/bank-accounts", company_id=run["company"])
    account = next(
        a for a in accounts["items"] if a["code"] == D["inputs"]["account"]["bank_account"]
    )
    assert account["ledger_balance_minor"] == adjusted["minor"]
    assert account["last_reconciled_period_end"] == D["inputs"]["account"]["statement_period_end"]
    ledger = run["ledger"]("1010", date_to=D["inputs"]["account"]["statement_period_end"])
    assert ledger["closing_balance_minor"] == adjusted["minor"]


# --- bank_ref on the ledger and journals (Day 3 left it open) ---------------------------------


def assert_bank_refs(actual: dict, spec: dict) -> None:
    for got, want in zip(actual["lines"], spec["lines"], strict=True):
        assert got["bank_ref"] == want["dimensions"].get("bank_ref"), (
            actual["journal_number"],
            got["line_number"],
        )


def test_a_j2_carries_bt_1005_from_the_match(run):
    payment = run["a_batch"]["payments"][0]
    posted = journal(run, payment["journal"]["id"])
    spec = journals_of(A)["A-J2"]
    assert_bank_refs(posted, spec)
    bank_line = next(ln for ln in posted["lines"] if ln["account"]["code"] == "1010")
    assert bank_line["bank_ref"] == A["inputs"]["bank_statement_line"]["id"] == "BT-1005"


def test_b_j2_and_c_j2_and_the_g_j2_stand_in_carry_their_bank_refs(run):
    posted_b = journal(run, run["b_batch"]["payments"][0]["journal"]["id"])
    assert_bank_refs(posted_b, journals_of(B)["B-J2"])
    posted_c = journal(run, run["c_receipt"]["journal"]["id"])
    assert_bank_refs(posted_c, journals_of(C)["C-J2"])
    stand_in = journal(run, run["g_j2"]["id"])
    assert_bank_refs(stand_in, journals_of(G)["G-J2"])
    refs = {
        "B-J2": next(ln for ln in posted_b["lines"] if ln["account"]["code"] == "1010")["bank_ref"],
        "C-J2": next(ln for ln in posted_c["lines"] if ln["account"]["code"] == "1010")["bank_ref"],
        "G-J2": next(ln for ln in stand_in["lines"] if ln["account"]["code"] == "1010")["bank_ref"],
    }
    assert refs == {"B-J2": "BT-1008", "C-J2": "BT-1009", "G-J2": "BT-1007"}


def test_every_matched_ledger_line_shows_its_bank_transaction_in_the_gl_ledger(run):
    rec = run["rec_closed"]
    ledger = run["ledger"]("1010")
    by_entry = {e["id"]: e for e in ledger["entries"]}
    bank_ids = {r["id"]: r["bank_txn_id"] for r in rec["rows"]}
    checked = 0
    for match in rec["matches"]:
        if match["status"] != "active":
            continue
        for entry_id in match["ledger_entry_ids"]:
            (bank_id,) = match["bank_transaction_ids"]
            assert by_entry[entry_id]["bank_ref"] == bank_ids[bank_id]
            checked += 1
    assert checked == 5 + 2 + 3  # five R1, two confirmed, three adjustment lines
    unmatched = [e for e in ledger["entries"] if e["bank_ref"] is None]
    labelled = run["labels"]
    open_ids = {labelled["L8"], labelled["L9"]}  # unpresented and in transit
    assert open_ids <= {e["id"] for e in unmatched}
    opening = [
        e
        for e in ledger["entries"]
        if e["id"] not in {x["ledger_entry_id"] for x in rec["ledger_lines"]}
    ]
    assert all(e["bank_ref"] is None for e in opening if e["gl_date"] < "2026-10-01")


# --- cross-company and segregation of duties, on a copy of the started reconciliation ---------


def test_another_company_cannot_see_the_statement_the_reconciliation_or_the_account(d4_recon_env):
    env = d4_recon_env
    api_factories.make_user(env, "mieg.treasurer", [("FC", "MIEG"), ("TREASURY_ANALYST", "MIEG")])
    client = env.client("mieg.treasurer")
    statement = client.get(f"{api_factories.API}/bank-statements/1")
    assert statement.status_code == 404
    assert statement.json()["detail"]["code"] == "not_found"
    for path in ("/reconciliations/1", "/bank-accounts/1", "/bank-accounts/1/mappings"):
        assert client.get(f"{api_factories.API}{path}").status_code == 404, path
    mcuk = env.company_ids["MCUK"]
    for path in ("/bank-accounts", "/bank-statements", "/reconciliations", "/suspense-items"):
        response = client.get(f"{api_factories.API}{path}", params={"company_id": mcuk})
        assert response.status_code == 404, path
    for path in ("/reconciliations/1/run-matching", "/reconciliations/1/submit"):
        assert client.post(f"{api_factories.API}{path}").status_code == 404, path
    assert (
        client.post(f"{api_factories.API}/reconciliations", json={"statement_id": 1}).status_code
        == 404
    )


def test_the_preparer_cannot_approve_reject_or_sign_off_their_own_work(d4_recon_env):
    env = d4_recon_env
    api_factories.make_user(
        env, "dual.user", [("FM", "MCUK"), ("FC", "MCUK")]
    )  # holds both prepare and approve: only segregation of duties stops them
    ctx = {"env": env, "company": env.company_ids["MCUK"], "clients": {}}
    rec = api(ctx, "dual.user", "GET", "/reconciliations", company_id=ctx["company"])["items"][0]
    rid = rec["id"]
    detail = api(ctx, "dual.user", "GET", f"/reconciliations/{rid}")
    ids = labels(detail)
    for wanted in D["inputs"]["manual_matches"]["matches"]:
        (proposal,) = [
            e
            for e in exceptions_of(detail, "reference_mismatch")
            if (e["bank_transaction_id"], e["ledger_entry_id"])
            == (ids[wanted["statement_row"]], ids[wanted["ledger_id"]])
        ]
        detail = api(
            ctx, "dual.user", "POST", f"/reconciliations/{rid}/exceptions/{proposal['id']}/confirm",
            {"reason": wanted["reason"]},
        )  # fmt: skip
    for kind in ("bank_charges", "suspense"):
        detail = api(
            ctx, "dual.user", "POST", f"/reconciliations/{rid}/adjustments", {"kind": kind}, 201
        )
    first = detail["adjustments"][0]
    assert first["allowed_actions"] == []  # the preparer is offered neither approve nor reject
    for action in ("approve", "reject"):
        response = call(
            ctx, "dual.user", "POST", f"/reconciliations/{rid}/adjustments/{first['id']}/{action}",
            {"reason": "my own"} if action == "reject" else None,
        )  # fmt: skip
        assert response.status_code == 403, action
        assert response.json()["detail"]["code"] == "segregation_of_duties"
    for adjustment in detail["adjustments"]:  # richard approves both
        api(
            ctx,
            "richard.ashworth",
            "POST",
            f"/reconciliations/{rid}/adjustments/{adjustment['id']}/approve",
        )
    # dual.user submits, so they can neither sign off nor reject the sign-off; richard can
    api(ctx, "dual.user", "POST", f"/reconciliations/{rid}/submit")
    view = api(ctx, "dual.user", "GET", f"/reconciliations/{rid}")
    assert view["allowed_actions"] == []
    for path, body in (("sign-off", None), ("reject-signoff", {"reason": "mine to sign"})):
        response = call(ctx, "dual.user", "POST", f"/reconciliations/{rid}/{path}", body)
        assert response.status_code == 403, path
        assert response.json()["detail"]["code"] == "segregation_of_duties"
    assert api(ctx, "richard.ashworth", "GET", f"/reconciliations/{rid}")["allowed_actions"] == [
        "sign_off",
        "reject_signoff",
    ]
    # a sign-off rejection returns it to the preparer with the reason on the record
    rejected = api(
        ctx, "richard.ashworth", "POST", f"/reconciliations/{rid}/reject-signoff",
        {"reason": "Please attach the bank advice"},
    )  # fmt: skip
    assert rejected["status"] == "in_progress" and rejected["submitted_by"] is None
    assert rejected["signoff_rejection"]["reason"] == "Please attach the bank advice"
    assert rejected["signoff_rejection"]["rejected_by"]["id"] == env.user_ids["richard.ashworth"]
    api(ctx, "dual.user", "POST", f"/reconciliations/{rid}/submit")
    closed = api(ctx, "richard.ashworth", "POST", f"/reconciliations/{rid}/sign-off")
    assert closed["status"] == "closed" and closed["signoff_rejection"] is None
