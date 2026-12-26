"""BAR ACCEPTANCE THROUGH HTTP (Day 3: scenarios A, B and C).

The demo actors of the plan table log in as themselves and walk each journey through the API.
Every figure, identifier, date and journal line is read from the frozen bar YAML at run time
(docs/financial-rules/bar/scenario-{A,B,C}.yaml); nothing is copied into this file. bank_ref
dimensions belong to Day 4 and are not asserted.
"""

from decimal import Decimal

import api_factories
import bar_journeys
import pytest
from bar_journeys import A, B, C, centi, journals_of

d3_template = api_factories.d3_template


@pytest.fixture(scope="module")
def run(d3_template, tmp_path_factory):
    """Walk A, B and C through the API once (tests/bar_journeys.py); every test reads the result."""
    env = api_factories.open_env(d3_template, tmp_path_factory.mktemp("bar"))
    yield bar_journeys.walk_abc(env)
    api_factories.close_env(env)


# --- shared journal assertion ---------------------------------------------------------------


def assert_journal(actual: dict, expected: dict, functional_currency: str) -> None:
    """Every line (account, side, currency, amount, rate, functional, dimensions), the totals,
    the GL date and the status. bank_ref dimensions are Day 4's and are not asserted."""
    assert actual["gl_date"] == expected["gl_date"]
    assert actual["status"] == expected["status"].lower()
    assert actual["currency_code"] == functional_currency
    assert actual["total_debit_minor"] == expected["totals"]["dr_functional_minor"]
    assert actual["total_credit_minor"] == expected["totals"]["cr_functional_minor"]
    assert actual["imbalance_minor"] == 0
    assert len(actual["lines"]) == len(expected["lines"])
    for got, want in zip(actual["lines"], expected["lines"], strict=True):
        assert got["line_number"] == want["line"]
        assert got["account"]["code"] == want["account"]
        assert got["side"] == want["side"]
        assert got["currency_code"] == want["txn_currency"]
        assert got["transaction_amount_minor"] == want["txn_amount_minor"]
        assert got["exchange_rate"] == want["rate"]
        assert got["functional_amount_minor"] == want["functional_amount_minor"]
        dimensions = want["dimensions"]
        if "bank_ref" in dimensions:
            continue
        expected_project = dimensions.get("project")
        assert (got["project"] or {}).get("code") == expected_project
        parties = {
            k: v for k, v in dimensions.items() if k in ("supplier", "contractor", "customer")
        }
        if parties:
            ((kind, code),) = parties.items()
            assert got["counterparty_type"] == kind
            assert got["counterparty_code"] == code
        else:
            assert got["counterparty_code"] is None
        if "invoice" in dimensions:
            assert got["reference"] == dimensions["invoice"]


def journal_of(run, document: dict) -> dict:
    assert document["journal"] is not None
    return run["journal"](document["journal"]["id"])


def project_balance(ledger: dict, project: str) -> int:
    return sum(
        e["debit_minor"] - e["credit_minor"]
        for e in ledger["entries"]
        if e["project_code"] == project
    )


def party_balance(ledger: dict, code: str) -> int:
    return sum(
        e["debit_minor"] - e["credit_minor"]
        for e in ledger["entries"]
        if e["counterparty_code"] == code
    )


# --- A: supplier to payment -----------------------------------------------------------------


def test_a_po_goes_draft_pending_approved_and_the_preparer_cannot_approve(run):
    po = run["a_po"]
    assert run["a_po_draft"]["status"] == "draft"
    assert run["a_po_draft"]["po_number"] == A["inputs"]["purchase_order"]["id"]
    assert run["a_po_self_approve"].status_code == 403
    assert run["a_po_self_approve"].json()["detail"]["code"] == "forbidden"
    assert po["status"] == "approved"
    assert po["prepared_by"]["id"] != po["approved_by"]["id"]
    assert po["total_minor"] == A["inputs"]["purchase_order"]["lines"][0]["line_total_minor"]
    assert po["currency_code"] == A["inputs"]["purchase_order"]["lines"][0]["line_total_currency"]


def test_a_goods_receipt_is_recorded_against_the_po(run):
    grn = run["a_grn"]
    assert grn["grn_number"] == A["inputs"]["goods_received"]["id"]
    assert grn["received_date"] == A["inputs"]["goods_received"]["date"]
    assert grn["lines"][0]["quantity_received_centi"] == centi(
        A["inputs"]["goods_received"]["quantity_tonnes"]
    )


def test_a_three_way_match_passes_with_zero_variance_and_the_due_date_follows_terms(run):
    inputs = A["inputs"]["supplier_invoice"]
    draft = run["a_invoice_draft"]
    assert draft["match"]["status"] == "matched"
    assert all(
        line["quantity_variance_centi"] == 0 and line["price_variance_minor"] == 0
        for line in draft["match"]["lines"]
    )
    assert draft["due_date"] == inputs["due_date"]
    assert draft["currency_code"] == inputs["currency"]
    assert draft["exchange_rate"] == A["inputs"]["rate_at_invoice_gl_date"]
    assert run["a_invoice_submitted"]["status"] == "pending_approval"
    assert run["a_invoice_self_approve"].status_code == 403
    assert run["a_invoice_self_approve"].json()["detail"]["code"] == "forbidden"


def test_a_invoice_approval_posts_a_j1_line_by_line(run):
    figures = A["expected"]["figures"]
    invoice = run["a_invoice"]
    assert invoice["status"] == "approved"
    assert invoice["total_minor"] == figures["invoice_amount_eur_minor"]
    assert invoice["functional_total_minor"] == figures["invoice_gbp_at_0_8650_minor"]
    assert invoice["prepared_by"]["id"] != invoice["approved_by"]["id"]
    journal = journal_of(run, invoice)
    assert_journal(journal, journals_of(A)["A-J1"], A["functional_currency"])
    assert journal["source"] == "ap_invoice"
    assert journal["source_reference"] == A["inputs"]["supplier_invoice"]["id"]
    assert journal["source_document"] == {
        "type": "supplier_invoice",
        "id": invoice["id"],
        "number": A["inputs"]["supplier_invoice"]["id"],
    }


def test_a_payment_proposal_shows_the_rate_functional_amount_and_realised_fx(run):
    figures = A["expected"]["figures"]
    proposal = run["a_proposal"]
    payment = next(
        p for p in proposal["payments"] if p["counterparty_code"] == A["inputs"]["supplier"]["code"]
    )
    assert payment["payment_rate"] == A["inputs"]["payment"]["bank_conversion_rate"]
    assert payment["amount_minor"] == figures["invoice_amount_eur_minor"]
    assert payment["functional_paid_minor"] == figures["gbp_paid_at_0_8700_minor"]
    assert payment["realised_fx_minor"] == figures["realised_fx_minor"]
    assert payment["realised_fx_direction"] == "loss"


def test_a_batch_sod_creator_approver_releaser_are_three_different_users(run):
    assert run["a_batch_creator_approve"].status_code == 403
    assert run["a_batch_creator_approve"].json()["detail"]["code"] == "forbidden"
    assert run["a_release_by_creator"].status_code == 403
    approver_release = run["a_release_by_approver"]
    assert approver_release.status_code == 403
    assert approver_release.json()["detail"]["code"] == "forbidden"
    batch = run["a_batch"]
    users = {batch["created_by"]["id"], batch["approved_by"]["id"], batch["released_by"]["id"]}
    assert len(users) == 3
    assert batch["status"] == "released"
    assert batch["payments"][0]["payment_number"] == A["inputs"]["payment"]["id"]


def test_a_release_posts_a_j2_line_by_line_with_realised_fx(run):
    figures = A["expected"]["figures"]
    payment = run["a_batch"]["payments"][0]
    assert payment["functional_paid_minor"] == figures["gbp_paid_at_0_8700_minor"]
    assert payment["realised_fx_minor"] == figures["realised_fx_minor"]
    journal = journal_of(run, payment)
    assert_journal(journal, journals_of(A)["A-J2"], A["functional_currency"])
    assert journal["source"] == "ap_payment"
    assert journal["source_document"]["number"] == A["inputs"]["payment"]["id"]
    assert journal["posted_by"]["id"] == run["a_batch"]["released_by"]["id"]


def test_a_po_open_commitment_supplier_balance_and_ledger_figures(run):
    figures = A["expected"]["figures"]
    po = run["a_po_after"]
    assert po["totals"]["open_minor"] == figures["open_po_commitment_after_invoice_eur_minor"]
    assert all(line["open_minor"] == 0 for line in po["lines"])
    assert po["totals"]["invoiced_minor"] == figures["invoice_amount_eur_minor"]
    assert run["a_invoice_after"]["balance"]["open_minor"] == 0
    assert run["a_invoice_after"]["payment_status"] == "paid"
    assert run["a_supplier_after"]["balances"] == [] or all(
        b["open_minor"] == 0 for b in run["a_supplier_after"]["balances"]
    )
    assert run["a_supplier_after"]["open_documents"] == []
    code = A["inputs"]["supplier"]["code"]
    assert (
        party_balance(run["ledger"]("2100"), code)
        == figures["supplier_balance_after_payment_minor"]
    )
    lct = A["inputs"]["project"]["code"]
    assert (
        project_balance(run["ledger"]("5100"), lct) == figures["project_lct_materials_cost_minor"]
    )
    assert run["ledger"]("7100")["closing_balance_minor"] == -figures["realised_fx_minor"]


# --- B: contractor dispute ------------------------------------------------------------------


def test_b_timesheet_hours_status_and_values_equal_the_bar(run):
    figures = B["expected"]["figures"]
    sheet = run["b_sheet"]
    assert sheet["hours_submitted"] == f"{Decimal(str(figures['hours_submitted'])):.2f}"
    assert sheet["hours_approved"] == f"{Decimal(str(figures['hours_approved'])):.2f}"
    assert sheet["hours_disputed"] == f"{Decimal(str(figures['hours_disputed'])):.2f}"
    assert sheet["hours_approved_centi"] == centi(figures["hours_approved"])
    assert sheet["status"] == "partially_approved"
    assert sheet["dispute_reason"] == B["inputs"]["dispute_reason"]
    assert sheet["timesheet_number"] == B["inputs"]["timesheet"]["id"]
    assert sheet["submitted_value_minor"] == figures["submitted_value_not_posted_minor"]
    assert sheet["approved_payable_minor"] == figures["approved_hours_payable_minor"]
    assert sheet["disputed_value_minor"] == figures["disputed_value_not_posted_minor"]
    assert sheet["approved_by"]["id"] == run["env"].user_ids["michael.brennan"]


def test_b_approver_rules_recorder_and_other_users_cannot_decide_and_a_reason_is_needed(run):
    assert run["b_recorder_approve"].status_code == 403
    assert run["b_recorder_approve"].json()["detail"]["code"] == "forbidden"
    assert run["b_other_approve"].status_code == 403
    assert run["b_other_approve"].json()["detail"]["code"] == "not_named_approver"
    assert run["b_no_reason"].status_code == 422
    assert run["b_no_reason"].json()["detail"]["code"] == "dispute_reason_required"
    assert run["b_approver_self_bill"].status_code == 403


def test_b_nothing_for_the_disputed_hours_reaches_the_ledger(run):
    assert run["b_ledger_5200_before"]["entries"] == []
    bill = run["b_bill"]
    assert bill["total_minor"] == B["expected"]["figures"]["approved_hours_payable_minor"]


def test_b_self_bill_is_for_approved_hours_and_needs_a_second_approver(run):
    assert run["b_bill_draft"]["invoice_type"] == "self_billed"
    assert run["b_bill_draft"]["supplier_invoice_number"] == B["inputs"]["payable_document"]["id"]
    assert run["b_bill_draft"]["lines"][0]["quantity_centi"] == centi(
        B["expected"]["figures"]["hours_approved"]
    )
    assert run["b_bill_preparer_approve"].status_code == 403
    assert run["b_bill"]["status"] == "approved"
    assert run["b_sheet_after"]["self_bill"]["number"] == B["inputs"]["payable_document"]["id"]


def test_b_j1_and_j2_line_by_line(run):
    journals = journals_of(B)
    j1 = journal_of(run, run["b_bill"])
    assert_journal(j1, journals["B-J1"], B["functional_currency"])
    assert j1["description"] == journals["B-J1"]["description"]
    payment = run["b_batch"]["payments"][0]
    assert payment["payment_number"] == B["inputs"]["payment"]["id"]
    assert payment["amount_minor"] == B["expected"]["figures"]["amount_paid_minor"]
    assert_journal(journal_of(run, payment), journals["B-J2"], B["functional_currency"])


def test_b_ledger_5200_lct_and_contractor_balance_zero_after_payment(run):
    figures = B["expected"]["figures"]
    lct = A["inputs"]["project"]["code"]
    assert (
        project_balance(run["ledger"]("5200"), lct)
        == figures["project_lct_subcontractor_cost_minor"]
    )
    code = B["inputs"]["contractor"]["code"]
    assert (
        party_balance(run["ledger"]("2100"), code)
        == figures["contractor_balance_after_payment_minor"]
    )
    contractor = run["b_contractor"]
    assert contractor["open_documents"] == []
    assert all(b["open_minor"] == 0 for b in contractor["balances"])
    assert contractor["assignments"][0]["assignment_number"] == B["inputs"]["assignment"]["id"]


# --- C: invoice, retention, receipt ---------------------------------------------------------


def test_c_invoice_retention_amount_due_due_date_equal_the_bar(run):
    figures = C["expected"]["figures"]
    invoice = run["c_invoice_draft"]
    assert invoice["invoice_number"] == C["inputs"]["invoice"]["id"]
    assert invoice["gross_minor"] == figures["amount_invoiced_gross_minor"]
    assert invoice["retention_minor"] == figures["retention_5pct_minor"]
    assert invoice["amount_due_minor"] == figures["amount_due_inv_uk_1195_minor"]
    assert invoice["due_date"] == C["inputs"]["payment_terms"]["due_date"]
    assert run["c_preparer_approve"].status_code == 403
    assert run["c_preparer_approve"].json()["detail"]["code"] == "forbidden"
    assert run["c_invoice"]["status"] == "approved"


def test_c_j1_and_j2_line_by_line(run):
    journals = journals_of(C)
    j1 = journal_of(run, run["c_invoice"])
    assert_journal(j1, journals["C-J1"], C["functional_currency"])
    assert j1["source_document"]["type"] == "customer_invoice"
    assert run["c_recorder_approve"].status_code == 403
    receipt = run["c_receipt"]
    assert receipt["status"] == "approved"
    assert receipt["amount_minor"] == C["expected"]["figures"]["receipt_2026_10_30_minor"]
    j2 = journal_of(run, receipt)
    assert_journal(j2, journals["C-J2"], C["functional_currency"])
    assert j2["source_document"]["type"] == "customer_receipt"


def test_c_outstanding_zero_and_retention_held_at_the_bar_date(run):
    figures = C["expected"]["figures"]
    after = run["c_invoice_after"]
    assert after["outstanding_minor"] == figures["trade_debtor_inv_uk_1195_after_receipt_minor"]
    assert after["received_minor"] == figures["receipt_2026_10_30_minor"]
    assert after["retention_held_minor"] == figures["retention_held_2026_10_31_minor"]
    code = C["inputs"]["customer"]["code"]
    assert (
        party_balance(run["ledger"]("1100"), code)
        == figures["trade_debtor_inv_uk_1195_after_receipt_minor"]
    )
    held = run["ledger"]("1110", date_to="2026-10-31")
    assert held["closing_balance_minor"] == figures["retention_held_2026_10_31_minor"]
    assert party_balance(held, code) == figures["retention_held_2026_10_31_minor"]
    ageing = run["c_ageing"]
    assert ageing["retention_held_functional_minor"] == figures["retention_held_2026_10_31_minor"]
    assert ageing["outstanding_functional_minor"] == 0
    customer = run["c_customer"]
    assert customer["open_documents"] == []
    assert (
        customer["balances"][0]["retention_held_minor"]
        == figures["retention_held_2026_10_31_minor"]
    )
