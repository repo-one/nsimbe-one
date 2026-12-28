"""BAR ACCEPTANCE THROUGH HTTP (Day 5: scenario E, scenario A's FX and the EUR 2m contract).

On a freshly seeded database, through the API only, with the demo actors of the Day 5 plan table:
the Day 3/4 walk (A, B, C, the opening balances, L1 L2 L3 L8 L9 and the G-J2 stand-in), then
hannah.doyle registers contract CT-UK-2026-007, emma.whitfield prepares and james.holloway
approves K-J1 (INV-UK-1201), hannah links milestone M1, emma.whitfield receives K-J2 into
BA-UK-EUR-01 (chosen from `/settlement-bank-accounts`) and richard.ashworth approves it, the Day 3
AP actors post BF-J1 (no PO), and harriet.lowe previews and prepares the October revaluation E-J1.
The preparer cannot approve it; richard.ashworth can, sees it in his approvals queue and (in this
isolated database only) approves it, which posts E-J1 unchanged.

Every figure, identifier, date, rate and journal line is read from the frozen bar YAML
(docs/financial-rules/bar/scenario-{A,E,H,day5-eur-2m-contract}.yaml) at run time; nothing is
copied into this file. Only the mapping from a YAML figure key to the response field is written
here, and a test checks that every YAML row is mapped.
"""

from decimal import ROUND_HALF_UP, Decimal

import api_factories
import bar_journeys
import pytest
from bar_journeys import A, E, K, api, call, journals_of
from sqlalchemy import select

from app.models import AuditLog

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d5_ledger_template = api_factories.d5_ledger_template

H = bar_journeys.H
E_FIGURES = E["expected"]["figures"]
K_FIGURES = K["expected"]["figures"]
ITEMS = {i["item"]: i for i in E["inputs"]["open_foreign_currency_monetary_balances"]}
# The response field of every row of E `expected.figures` (the item figures are read per item).
E_FIGURE_FIELDS = {
    "e1_revalued_minor": ("item", "E1", "revalued_minor"),
    "e1_unrealised_fx_minor": ("item", "E1", "unrealised_fx_minor"),
    "e2_revalued_minor": ("item", "E2", "revalued_minor"),
    "e2_unrealised_fx_minor": ("item", "E2", "unrealised_fx_minor"),
    "e3_revalued_minor": ("item", "E3", "revalued_minor"),
    "e3_unrealised_fx_minor": ("item", "E3", "unrealised_fx_minor"),
    "net_unrealised_fx_7200_minor": ("top", None, "net_unrealised_minor"),
    "journal_total_dr_eq_cr_minor": ("top", None, "total_debit_minor"),
    "journal_status": ("status", None, "status"),
    "items_revalued": ("top", None, "items_count"),
}


def signed(side: str, minor: int) -> int:
    return minor if side == "Dr" else -minor


def assert_lines(actual_lines: list[dict], expected: dict, *, shape: str) -> None:
    """Every line of a bar journal. `shape` is `gl` (the GL journal detail) or `fx` (the revaluation
    detail's `journal_lines`)."""
    assert len(actual_lines) == len(expected["lines"])
    for got, want in zip(actual_lines, expected["lines"], strict=True):
        label = f"{expected['id']} line {want['line']}"
        assert got["line_number"] == want["line"], label
        assert (got["account"]["code"] if shape == "gl" else got["account_code"]) == want[
            "account"
        ], label
        assert got["side"] == want["side"], label
        assert got["currency_code"] == want["txn_currency"], label
        assert got["transaction_amount_minor"] == want["txn_amount_minor"], label
        assert got["exchange_rate"] == want["rate"], label
        assert got["functional_amount_minor"] == want["functional_amount_minor"], label
        dims = want["dimensions"]
        if shape == "gl":
            assert (got["project"] or {}).get("code") == dims.get("project"), label
        parties = {k: v for k, v in dims.items() if k in ("customer", "supplier")}
        if parties:
            ((kind, code),) = parties.items()
            assert got["counterparty_type"] == kind, label
            assert got["counterparty_code"] == code, label
        else:
            assert got["counterparty_code"] is None, label
        if "invoice" in dims:
            assert got["reference"] == dims["invoice"], label


def assert_journal(actual: dict, expected: dict, functional_currency: str) -> None:
    assert actual["gl_date"] == expected["gl_date"]
    assert actual["status"] == expected["status"].lower() == "posted"
    assert actual["currency_code"] == functional_currency
    assert actual["total_debit_minor"] == expected["totals"]["dr_functional_minor"]
    assert actual["total_credit_minor"] == expected["totals"]["cr_functional_minor"]
    assert actual["imbalance_minor"] == 0
    assert_lines(actual["lines"], expected, shape="gl")


def entries_of(ledger: dict, **match) -> list[dict]:
    return [e for e in ledger["entries"] if all(e[k] == v for k, v in match.items())]


def balance(entries: list[dict]) -> int:
    return sum(e["debit_minor"] - e["credit_minor"] for e in entries)


@pytest.fixture(scope="module")
def run(d4_ledger_template, tmp_path_factory):
    """Day 5's walk through the API once; the tests read the recorded responses."""
    env = api_factories.open_env(d4_ledger_template, tmp_path_factory.mktemp("d5bar"))
    ctx = api_factories.d4_context(env)
    bar_journeys.walk_day5(ctx)  # the contract, K-J1, the M1 link, K-J2 and BF-J1
    ctx["contract_detail"] = api(ctx, "hannah.doyle", "GET", f"/contracts/{ctx['contract']['id']}")
    ctx["k_j1"] = api(
        ctx, "richard.ashworth", "GET", f"/journals/{ctx['k_invoice']['journal']['id']}"
    )
    ctx["k_j2"] = api(
        ctx, "richard.ashworth", "GET", f"/journals/{ctx['k_receipt']['journal']['id']}"
    )
    ctx["bf_j1"] = api(
        ctx, "richard.ashworth", "GET", f"/journals/{ctx['bf_invoice']['journal']['id']}"
    )

    # E: harriet.lowe previews and prepares (the template left it unprepared).
    bar_journeys.prepare_bar_revaluation(ctx)
    rid = ctx["e_revaluation"]["id"]
    ctx["k_invoice_proposed"] = api(
        ctx, "emma.whitfield", "GET", f"/customer-invoices/{ctx['k_invoice']['id']}"
    )
    ctx["e_harriet"] = api(ctx, "harriet.lowe", "GET", f"/fx-revaluations/{rid}")
    ctx["e_richard"] = api(ctx, "richard.ashworth", "GET", f"/fx-revaluations/{rid}")
    ctx["e_list"] = api(
        ctx, "richard.ashworth", "GET", "/fx-revaluations", company_id=ctx["company"]
    )
    ctx["harriet_approve"] = call(ctx, "harriet.lowe", "POST", f"/fx-revaluations/{rid}/approve")
    ctx["harriet_reject"] = call(
        ctx, "harriet.lowe", "POST", f"/fx-revaluations/{rid}/reject", {"reason": "my own work"}
    )
    ctx["queue_richard"] = api(
        ctx, "richard.ashworth", "GET", "/approvals", company_id=ctx["company"]
    )
    ctx["queue_harriet"] = api(ctx, "harriet.lowe", "GET", "/approvals", company_id=ctx["company"])
    ctx["gl_pending"] = api(
        ctx, "richard.ashworth", "GET", f"/journals/{ctx['e_revaluation']['journal']['id']}"
    )
    ctx["gl_approve_refused"] = call(
        ctx,
        "richard.ashworth",
        "POST",
        f"/journals/{ctx['e_revaluation']['journal']['id']}/approve",
    )
    ctx["second_prepare"] = call(
        ctx,
        "harriet.lowe",
        "POST",
        "/fx-revaluations",
        {"company_id": ctx["company"], "period_id": ctx["e_period"]["id"]},
    )
    as_at = E["inputs"]["revaluation_date"]
    summary_params = {"as_at": as_at}
    contract_id = ctx["contract"]["id"]
    ctx["summary_before"] = api(
        ctx, "richard.ashworth", "GET", f"/contracts/{contract_id}/fx-summary", **summary_params
    )
    ctx["exposure_before"] = api(
        ctx, "richard.ashworth", "GET", "/fx-exposure", company_id=ctx["company"], as_at=as_at
    )

    # In this isolated database richard.ashworth approves E-J1, which posts it unchanged.
    bar_journeys.approve_bar_revaluation(ctx)
    ctx["e_posted_list"] = api(
        ctx, "richard.ashworth", "GET", "/fx-revaluations", company_id=ctx["company"]
    )
    ctx["gl_posted"] = api(
        ctx, "richard.ashworth", "GET", f"/journals/{ctx['e_revaluation']['journal']['id']}"
    )
    ctx["summary_after"] = api(
        ctx, "richard.ashworth", "GET", f"/contracts/{contract_id}/fx-summary", **summary_params
    )
    ctx["exposure_after"] = api(
        ctx, "richard.ashworth", "GET", "/fx-exposure", company_id=ctx["company"], as_at=as_at
    )
    ctx["approve_again"] = call(ctx, "richard.ashworth", "POST", f"/fx-revaluations/{rid}/approve")
    ctx["queue_after"] = api(
        ctx, "richard.ashworth", "GET", "/approvals", company_id=ctx["company"]
    )
    ctx["ledgers"] = {
        code: api(
            ctx, "richard.ashworth", "GET", "/ledger", company_id=ctx["company"], account_code=code
        )
        for code in ("1020", "1100", "2100", "7100", "7200")
    }
    ctx["register"] = api(
        ctx,
        "richard.ashworth",
        "GET",
        "/fx-realised",
        company_id=ctx["company"],
        date_from="2026-10-01",
        date_to=as_at,
    )
    ctx["journals_after"] = api(
        ctx, "richard.ashworth", "GET", "/journals", company_id=ctx["company"]
    )
    ctx["journal_details"] = {
        j["id"]: api(ctx, "richard.ashworth", "GET", f"/journals/{j['id']}")
        for j in ctx["journals_after"]
    }
    ctx["a_journals"] = {
        key: next(j for j in ctx["journals_after"] if (j["source"], j["source_reference"]) == key)
        for key in (
            ("ap_invoice", A["inputs"]["supplier_invoice"]["id"]),
            ("ap_payment", A["inputs"]["payment"]["id"]),
        )
    }
    yield ctx
    api_factories.close_env(env)


# --- the contract, K-J1, K-J2, BF-J1 ----------------------------------------------------------


def test_contract_is_registered_with_the_yaml_milestones_and_the_looked_up_signing_rate(run):
    contract, inputs = run["contract_detail"], K["inputs"]
    assert contract["contract_number"] == inputs["project"]["contract"]
    assert contract["customer"]["code"] == inputs["customer"]["code"]
    assert contract["project"]["code"] == inputs["project"]["code"]
    assert contract["contract_value_minor"] == inputs["project"]["contract_value_eur_minor"]
    assert contract["signed_on"] == inputs["project"]["signed_date"]
    assert contract["signing_rate"] == inputs["rate_at_signing"]  # looked up, never sent
    assert "signing_rate" not in run["contract_body"]
    assert contract["status"] == "active"
    assert contract["created_by"]["id"] == run["env"].user_ids["hannah.doyle"]
    assert [m["code"] for m in contract["milestones"]] == [m["id"] for m in inputs["milestones"]]
    for got, want in zip(contract["milestones"], inputs["milestones"], strict=True):
        assert got["amount_minor"] == want["eur_minor"]
        assert Decimal(got["share_percent"]) == Decimal(want["share_pct"])
    assert (
        sum(m["amount_minor"] for m in contract["milestones"]) == contract["contract_value_minor"]
    )


def test_milestone_m1_is_linked_to_the_invoice_by_the_project_accountant(run):
    assert run["contract_linked"]["milestones_linked_count"] == 1
    contract = api(run, "hannah.doyle", "GET", f"/contracts/{run['contract']['id']}")
    m1 = contract["milestones"][0]
    assert m1["customer_invoice"]["invoice_number"] == K["inputs"]["m1_invoice"]["id"]
    assert m1["customer_invoice"]["gross_minor"] == K["inputs"]["m1_invoice"]["eur_minor"]
    assert m1["linked_by"]["id"] == run["env"].user_ids["hannah.doyle"]
    assert [m["customer_invoice"] for m in contract["milestones"][1:]] == [None, None]
    assert contract["milestones_linked_count"] == 1
    # the link is set once
    again = call(
        run,
        "hannah.doyle",
        "POST",
        f"/contracts/{contract['id']}/milestones/{m1['id']}/link-invoice",
        {"customer_invoice_id": run["k_invoice"]["id"]},
    )
    assert again.status_code == 409 and again.json()["detail"]["code"] == "milestone_already_linked"


def test_k_j1_milestone_invoice_matches_the_bar_line_by_line(run):
    spec = bar_journeys.k_journals()["K-J1"]
    assert_journal(run["k_j1"], spec, K["functional_currency"])
    assert run["k_j1"]["source"] == "ar_invoice"
    assert run["k_j1"]["prepared_by"]["id"] == run["env"].user_ids["emma.whitfield"]
    assert run["k_j1"]["approved_by"]["id"] == run["env"].user_ids["james.holloway"]
    invoice = run["k_invoice"]
    assert invoice["invoice_number"] == K["inputs"]["m1_invoice"]["id"]
    assert invoice["exchange_rate"] == K["inputs"]["m1_invoice"]["rate"]
    assert invoice["functional_gross_minor"] == K_FIGURES["m1_invoiced_gbp_minor"]


def test_k_j2_receipt_into_the_eur_bank_account_matches_the_bar_line_by_line(run):
    spec = bar_journeys.k_journals()["K-J2"]
    assert_journal(run["k_j2"], spec, K["functional_currency"])
    assert run["k_j2"]["source"] == "ar_receipt"
    assert run["k_j2"]["prepared_by"]["id"] == run["env"].user_ids["emma.whitfield"]
    assert run["k_j2"]["approved_by"]["id"] == run["env"].user_ids["richard.ashworth"]
    receipt, inputs = run["k_receipt"], K["inputs"]["receipt"]
    # the bank account of the 1020 line is the receipt's bank account
    assert receipt["bank_account_code"] == inputs["bank_account"]
    assert (
        receipt["bank_gl_account_code"]
        == inputs["account"]
        == run["k_j2"]["lines"][0]["account"]["code"]
    )
    assert receipt["bank_account_currency"] == spec["lines"][0]["txn_currency"]
    assert receipt["bank_account_id"] in {a["id"] for a in run["k_bank_choices"]}
    default = [a for a in run["k_bank_choices"] if a["is_default"]]
    assert [a["currency_code"] for a in default] == [K["functional_currency"]]
    assert receipt["receipt_rate"] == spec["lines"][0]["rate"]
    assert receipt["realised_fx_minor"] == K_FIGURES["realised_fx_minor"]
    assert receipt["realised_fx_direction"] == "gain"
    assert receipt["functional_amount_minor"] == K_FIGURES["receipt_gbp_at_0_8710_minor"]
    assert receipt["carrying_amount_minor"] == K_FIGURES["debtor_cleared_at_carrying_rate_minor"]


def test_the_invoice_shows_its_carrying_amount_before_and_after_the_revaluation_posts(run):
    before = run["k_invoice_proposed"]  # E-J1 proposed: no posted revaluation yet
    assert before["outstanding_minor"] == K_FIGURES["open_debtor_at_31_oct_eur_minor"]
    assert (
        before["carrying_amount_minor"]
        == K_FIGURES["open_debtor_carrying_before_revaluation_minor"]
    )
    assert before["revaluation_adjustment_minor"] == 0 and before["last_revaluation"] is None
    assert before["carrying_rate"] == K["inputs"]["m1_invoice"]["rate"]  # the document rate
    after = api(run, "emma.whitfield", "GET", f"/customer-invoices/{run['k_invoice']['id']}")
    assert after["outstanding_minor"] == K_FIGURES["open_debtor_at_31_oct_eur_minor"]
    assert after["carrying_rate"] == E["inputs"]["closing_rate"]
    assert after["revaluation_adjustment_minor"] == E_FIGURES["e2_unrealised_fx_minor"]
    last = after["last_revaluation"]
    assert last["revaluation_number"] == run["e_revaluation"]["revaluation_number"]
    assert last["closing_rate"] == E["inputs"]["closing_rate"]
    assert last["adjustment_minor"] == E_FIGURES["e2_unrealised_fx_minor"]
    assert after["carrying_amount_minor"] == E_FIGURES["e2_revalued_minor"]


def test_bf_j1_bayern_invoice_matches_scenario_h(run):
    spec = journals_of(H)["BF-J1"]
    assert_journal(run["bf_j1"], spec, E["functional_currency"])
    assert run["bf_j1"]["prepared_by"]["id"] == run["env"].user_ids["sophie.hartley"]
    assert run["bf_j1"]["approved_by"]["id"] == run["env"].user_ids["james.holloway"]


# --- E: the revaluation ---------------------------------------------------------------------


def revaluation_items(revaluation: dict) -> dict[str, dict]:
    """The items by the bar's labels E1..E3 (ordered by account, counterparty, reference)."""
    items = revaluation["items"]
    assert [i["item_number"] for i in items] == list(range(1, len(items) + 1))
    return {f"E{n}": item for n, item in enumerate(items, start=1)}


def test_the_preview_saves_nothing_and_equals_what_is_prepared(run):
    preview, prepared = run["e_preview"], run["e_harriet"]
    for key in (
        "items",
        "journal_lines",
        "total_gain_minor",
        "total_loss_minor",
        "items_count",
        "net_unrealised_minor",
        "total_debit_minor",
        "total_credit_minor",
        "revaluation_date",
        "functional_currency",
    ):
        assert preview[key] == prepared[key], key
    assert (
        preview["period"]["id"] == run["e_period"]["id"] and preview["period"]["status"] == "open"
    )


def test_e_items_are_exactly_the_three_foreign_currency_monetary_balances(run):
    items = revaluation_items(run["e_harriet"])
    assert len(items) == len(ITEMS) == 3  # nothing else is revalued (A's creditor nets to zero)
    closing = E["inputs"]["closing_rate"]
    for label, want in ITEMS.items():
        got = items[label]
        assert got["account_code"] == want["account"], label
        assert got["currency_code"] == "EUR", label
        assert got["closing_rate"] == closing, label
        assert got["transaction_balance_minor"] == signed(
            want["eur_balance_side"], want["eur_balance_minor"]
        ), label
        assert got["carrying_minor"] == signed(
            want["gbp_carrying_side"], want["gbp_carrying_minor"]
        ), label
    spec = journals_of(E)["E-J1"]
    assert items["E1"]["bank_account_code"] == ITEMS["E1"]["counterparty"]
    assert (
        items["E1"]["item_kind"] == "bank"
        and items["E1"]["reference"] == ITEMS["E1"]["counterparty"]
    )
    assert items["E1"]["linked_document"] is None
    e2_dims = next(
        line["dimensions"]
        for line in spec["lines"]
        if line["dimensions"].get("source_item") == "E2" and "invoice" in line["dimensions"]
    )
    e3_dims = next(
        line["dimensions"]
        for line in spec["lines"]
        if line["dimensions"].get("source_item") == "E3" and "invoice" in line["dimensions"]
    )
    assert items["E2"]["item_kind"] == "debtor"
    assert items["E2"]["counterparty_type"] == "customer"
    assert items["E2"]["counterparty_code"] == e2_dims["customer"]
    assert items["E2"]["linked_document"] == {
        "type": "customer_invoice",
        "id": run["k_invoice"]["id"],
        "number": e2_dims["invoice"],
    }
    assert items["E3"]["item_kind"] == "creditor"
    assert items["E3"]["counterparty_type"] == "supplier"
    assert items["E3"]["counterparty_code"] == e3_dims["supplier"]
    assert items["E3"]["linked_document"]["type"] == "supplier_invoice"
    assert items["E3"]["linked_document"]["number"] == e3_dims["invoice"]
    assert items["E3"]["linked_document"]["id"] == run["bf_invoice"]["id"]
    for label in ITEMS:
        assert items[label]["counterparty_name"] or label == "E1"


def test_the_closing_rate_is_the_exchange_rate_of_the_date_not_a_typed_value(run):
    page = api(
        run,
        "sophie.hartley",
        "GET",
        "/exchange-rates",
        **{"from": "EUR", "to": "GBP"},
        date_from=E["inputs"]["revaluation_date"],
        date_to=E["inputs"]["revaluation_date"],
    )
    assert [r["rate"] for r in page["items"]] == [E["inputs"]["closing_rate"]]
    assert page["items"][0]["source"] == "synthetic_bar" and page["items"][0]["is_synthetic"]


def test_e_figures_every_yaml_row_is_mapped_and_equal(run):
    assert set(E_FIGURE_FIELDS) == set(E_FIGURES)  # nothing in the YAML is unmapped
    revaluation = run["e_harriet"]
    items = revaluation_items(revaluation)
    for key, (where, label, field) in E_FIGURE_FIELDS.items():
        if where == "item":
            actual = items[label][field]
            if key.endswith("_revalued_minor"):
                actual = abs(actual)  # the YAML gives the balance as a magnitude with its side
        elif where == "status":
            actual = revaluation[field].capitalize()
        else:
            actual = revaluation[field]
        assert actual == E_FIGURES[key], key
    assert revaluation["total_credit_minor"] == E_FIGURES["journal_total_dr_eq_cr_minor"]


def test_the_exact_half_goes_through_half_up(run):
    e3 = revaluation_items(run["e_harriet"])["E3"]
    exact = Decimal(abs(e3["transaction_balance_minor"])) * Decimal(E["inputs"]["closing_rate"])
    assert exact % 1 == Decimal("0.5")  # the bar's one exact half
    assert abs(e3["revalued_minor"]) == int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    assert e3["revalued_minor"] == -E_FIGURES["e3_revalued_minor"]  # a credit: Dr + is negative


def test_e_j1_is_proposed_with_every_line_of_the_bar(run):
    spec = journals_of(E)["E-J1"]
    revaluation = run["e_harriet"]
    assert revaluation["status"] == spec["status"].lower() == "proposed"
    assert revaluation["journal_status"] == "pending_approval"
    assert revaluation["revaluation_date"] == spec["gl_date"]
    assert revaluation["revaluation_number"] == "FXR-UK-2026-10-01"
    assert_lines(revaluation["journal_lines"], spec, shape="fx")
    assert revaluation["total_debit_minor"] == spec["totals"]["dr_functional_minor"]
    assert revaluation["total_credit_minor"] == spec["totals"]["cr_functional_minor"]
    assert revaluation["posted_at"] is None and revaluation["approved_by"] is None
    assert revaluation["prepared_by"]["id"] == run["env"].user_ids["harriet.lowe"]
    # the revalued item's lines carry transaction amount 0; the 7200 lines are functional at 1.0000
    items = revaluation_items(revaluation)
    for label, item in items.items():
        by_number = {line["line_number"]: line for line in revaluation["journal_lines"]}
        assert by_number[item["item_journal_line_number"]]["transaction_amount_minor"] == 0
        assert by_number[item["fx_journal_line_number"]]["account_code"] == "7200"
        assert by_number[item["fx_journal_line_number"]]["exchange_rate"] == "1.0000"
        source = next(
            line for line in spec["lines"] if line["line"] == item["item_journal_line_number"]
        )
        assert source["dimensions"]["source_item"].startswith(label)
    # the journal link and the ledger status of the pending journal
    gl = run["gl_pending"]
    assert gl["source"] == "fx_revaluation" and gl["status"] == "pending_approval"
    assert gl["id"] == revaluation["journal"]["id"]
    assert gl["gl_date"] == spec["gl_date"]
    assert gl["total_debit_minor"] == spec["totals"]["dr_functional_minor"]
    assert gl["allowed_actions"] == []  # the GL does not offer actions on an FX journal


def test_the_gl_refuses_to_approve_an_fx_journal(run):
    refused = run["gl_approve_refused"]
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "subledger_journal"


def test_one_live_revaluation_per_period(run):
    again = run["second_prepare"]
    assert again.status_code == 409
    assert again.json()["detail"]["code"] in {"revaluation_exists", "invalid_status"}


def test_the_preparer_cannot_approve_or_reject_and_is_not_offered_the_action(run):
    for key in ("harriet_approve", "harriet_reject"):
        response = run[key]
        assert response.status_code == 403, key
        assert response.json()["detail"]["code"] == "segregation_of_duties", key
    assert run["e_harriet"]["allowed_actions"] == []
    assert run["e_list"]["items"][0]["allowed_actions"] == ["approve", "reject"]  # richard's view
    assert run["e_richard"]["allowed_actions"] == ["approve", "reject"]
    assert "approve" in run["e_richard"]["allowed_actions"]


def test_the_approver_sees_it_in_the_queue_and_the_preparer_does_not(run):
    revaluation = run["e_revaluation"]
    mine = [i for i in run["queue_richard"]["items"] if i["type"] == "fx_revaluation"]
    assert [(i["id"], i["number"], i["action"]) for i in mine] == [
        (revaluation["id"], revaluation["revaluation_number"], "approve")
    ]
    assert mine[0]["currency_code"] == E["functional_currency"]
    assert mine[0]["amount_minor"] == E_FIGURES["journal_total_dr_eq_cr_minor"]
    assert mine[0]["counterparty"] == "MCUK October 2026"
    assert not [i for i in run["queue_harriet"]["items"] if i["type"] == "fx_revaluation"]
    assert not [i for i in run["queue_after"]["items"] if i["type"] == "fx_revaluation"]


def test_approval_by_a_second_user_posts_e_j1_unchanged(run):
    proposed, posted = run["e_harriet"], run["e_posted"]
    spec = journals_of(E)["E-J1"]
    assert posted["status"] == "posted" and posted["journal_status"] == "posted"
    assert posted["approved_by"]["id"] == run["env"].user_ids["richard.ashworth"]
    assert posted["approved_by"]["id"] != posted["prepared_by"]["id"]
    assert posted["posted_at"] is not None and posted["allowed_actions"] == []
    assert posted["journal_lines"] == proposed["journal_lines"]  # unchanged
    assert posted["items"] == proposed["items"]
    assert posted["journal"]["id"] == proposed["journal"]["id"]
    gl = run["gl_posted"]
    assert gl["status"] == "posted" and gl["source"] == "fx_revaluation"
    assert gl["journal_number"].startswith("FX-UK-2026-10-")
    assert_journal(gl, {**spec, "status": "Posted"}, E["functional_currency"])
    assert run["approve_again"].status_code == 409
    assert run["approve_again"].json()["detail"]["code"] == "invalid_status"
    assert run["e_posted_list"]["items"][0]["status"] == "posted"


def test_after_posting_the_ledger_carries_the_revalued_figures(run):
    one = run["ledgers"]["1020"]
    assert (
        balance(one["entries"]) == E_FIGURES["e1_revalued_minor"]
    )  # 1020 holds only the EUR account
    noordzee = bar_journeys.dimension(journals_of(E)["E-J1"], "customer")
    assert (
        balance(entries_of(run["ledgers"]["1100"], counterparty_code=noordzee))
        == E_FIGURES["e2_revalued_minor"]
    )
    bayern = bar_journeys.dimension(journals_of(E)["E-J1"], "supplier")
    assert (
        balance(entries_of(run["ledgers"]["2100"], counterparty_code=bayern))
        == -E_FIGURES["e3_revalued_minor"]
    )
    # 7200 holds the net unrealised gain (credit)
    assert balance(run["ledgers"]["7200"]["entries"]) == -E_FIGURES["net_unrealised_fx_7200_minor"]
    exposure = run["exposure_after"]
    carrying = {item["account_code"]: item["carrying_minor"] for item in exposure["items"]}
    assert carrying["1020"] == E_FIGURES["e1_revalued_minor"]
    assert carrying["1100"] == E_FIGURES["e2_revalued_minor"]
    assert carrying["2100"] == -E_FIGURES["e3_revalued_minor"]
    # the position's transaction balances are untouched by the revaluation
    transaction = {
        item["account_code"]: item["transaction_balance_minor"] for item in exposure["items"]
    }
    for want in ITEMS.values():
        assert transaction[want["account"]] == signed(
            want["eur_balance_side"], want["eur_balance_minor"]
        )


def test_before_posting_the_exposure_carries_the_pre_revaluation_figures(run):
    carrying = {
        item["account_code"]: item["carrying_minor"] for item in run["exposure_before"]["items"]
    }
    for want in ITEMS.values():
        assert carrying[want["account"]] == signed(
            want["gbp_carrying_side"], want["gbp_carrying_minor"]
        )
    eur = next(c for c in run["exposure_before"]["currencies"] if c["currency_code"] == "EUR")
    assert eur["as_at_rate"] == E["inputs"]["closing_rate"]
    assert eur["missing_rate_message"] is None


# --- the contract's FX summary --------------------------------------------------------------


def test_contract_fx_summary_is_all_17_yaml_figures_and_does_not_depend_on_the_revaluation(run):
    assert len(K_FIGURES) == 17
    for stage in ("summary_before", "summary_after"):
        summary = run[stage]
        assert summary["as_at"] == K["inputs"]["month_end_date"]
        assert summary["closing_rate"] == K["inputs"]["month_end_closing_rate"]
        assert summary["signing_rate"] == K["inputs"]["rate_at_signing"]
        for key, want in K_FIGURES.items():
            assert summary[key] == want, f"{stage}: {key}"


def test_contract_exposure_shows_the_unbilled_movement_labelled_not_posted(run):
    (exposure,) = run["exposure_before"]["contracts"]
    assert exposure["contract_number"] == K["inputs"]["project"]["contract"]
    assert exposure["unbilled_minor"] == K_FIGURES["unbilled_contract_value_eur_minor"]
    assert (
        exposure["unbilled_at_signing_rate_minor"]
        == K_FIGURES["unbilled_exposure_at_signing_rate_minor"]
    )
    assert (
        exposure["unbilled_at_as_at_rate_minor"]
        == K_FIGURES["unbilled_exposure_at_closing_rate_minor"]
    )
    assert (
        exposure["movement_since_signing_minor"]
        == K_FIGURES["fx_movement_on_unbilled_exposure_since_signing_not_posted_minor"]
    )
    assert "not posted" in exposure["label"].lower()


def test_the_unbilled_movement_appears_in_no_journal(run):
    movement = K_FIGURES["fx_movement_on_unbilled_exposure_since_signing_not_posted_minor"]
    unbilled = K_FIGURES["unbilled_contract_value_eur_minor"]
    for journal in run["journal_details"].values():
        for line in journal["lines"]:
            assert line["functional_amount_minor"] != movement, journal["journal_number"]
            assert line["transaction_amount_minor"] not in (movement, unbilled), journal[
                "journal_number"
            ]
    # nothing but E-J1 touches 7200 and the register's 7100 holds only settlements
    touching_7200 = {
        j["journal_number"]
        for j in run["journal_details"].values()
        if any(line["account"]["code"] == "7200" for line in j["lines"])
    }
    assert touching_7200 == {run["gl_posted"]["journal_number"]}


# --- realised FX ----------------------------------------------------------------------------


def test_the_realised_fx_register_shows_a_and_k_and_agrees_with_the_ledger(run):
    register = run["register"]
    a_pay, a_fig = A["inputs"]["payment"]["id"], A["expected"]["figures"]
    rows = register["rows"]
    a_row = next(r for r in rows if r["settlement_number"] == a_pay)
    assert a_row["settlement_kind"] == "ap_payment"
    assert a_row["realised_fx_minor"] == a_fig["realised_fx_minor"]
    assert a_row["direction"] == "loss"
    assert a_row["document_number"] == A["inputs"]["supplier_invoice"]["id"]
    assert a_row["currency_code"] == "EUR" and a_row["traced"]
    k_row = next(r for r in rows if r["settlement_kind"] == "ar_receipt")
    assert k_row["realised_fx_minor"] == K_FIGURES["realised_fx_minor"]
    assert k_row["direction"] == "gain"
    assert k_row["document_number"] == K["inputs"]["m1_invoice"]["id"]
    assert k_row["transaction_amount_minor"] == K_FIGURES["receipt_eur_minor"]
    assert k_row["carrying_cleared_minor"] == K_FIGURES["debtor_cleared_at_carrying_rate_minor"]
    assert k_row["functional_settled_minor"] == K_FIGURES["receipt_gbp_at_0_8710_minor"]
    assert k_row["settlement_number"] == run["k_receipt"]["receipt_number"]
    assert register["register_total_minor"] == sum(r["realised_fx_minor"] for r in rows)
    assert register["register_total_minor"] == register["ledger_7100_movement_minor"]
    assert register["agrees"] is True
    assert register["functional_currency"] == E["functional_currency"]
    assert all(r["journal_line_number"] >= 1 for r in rows)


def test_scenario_a_journals_are_unchanged_by_day_5(run):
    for (source, _reference), summary in run["a_journals"].items():
        spec_id = "A-J1" if source == "ap_invoice" else "A-J2"
        spec = journals_of(A)[spec_id]
        detail = run["journal_details"][summary["id"]]
        assert_journal(detail, spec, A["functional_currency"])
    j2 = run["journal_details"][
        next(j["id"] for (s, _), j in run["a_journals"].items() if s == "ap_payment")
    ]
    realised = next(line for line in j2["lines"] if line["account"]["code"] == "7100")
    assert (
        realised["side"] == "Dr"
        and realised["functional_amount_minor"] == -A["expected"]["figures"]["realised_fx_minor"]
    )


# --- audit ----------------------------------------------------------------------------------


def test_every_day_5_workflow_step_is_audited(run):
    with run["env"].session() as db:
        actions = set(db.scalars(select(AuditLog.action)))
    assert {
        "contract.created",
        "contract.milestone_linked",
        "fx_revaluation.prepared",
        "fx_revaluation.approved",
        "fx_revaluation.posted",
    } <= actions
