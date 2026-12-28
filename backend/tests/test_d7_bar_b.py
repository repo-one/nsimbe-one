"""Day 7 P3: bar scenario B at engine level, from scenario-B.yaml at run time.

B-J1 and B-J2 are posted by Day 3 (self-bill and payment batch through the AP engine) and B-J2's
`bank_ref` comes from Day 4's matching: the `recon` world builds exactly that. Day 7 adds the
read-only cost-flow view; this module asserts every key of `expected.figures`, both journals
re-read and linked from the view, the Day 6 project actual-cost line, the five-way reconciliation,
the disputed hours' absence from the books, the contingent liability wording and that the view
changes and posts nothing. No bar figure, identifier, date or rate is written in this file.
"""

import re
from datetime import date

import ap_world
import bank_world
import gl_world
import pytest
from ap_world import assert_journal_matches_bar, centi, ledger_balance, scenario
from sqlalchemy import func, select

from app.engines.contractors import timesheet_cost_flow
from app.engines.errors import DocumentError
from app.models import (
    AuditLog,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    SupplierInvoice,
    SupplierPayment,
    Timesheet,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap
bank_template = bank_world.bank_template
recon_template = bank_world.recon_template
recon = bank_world.recon

BAR_MD = gl_world.BAR / "scenario-B.md"


def _b() -> dict:
    return scenario("B")


def _journal(journal_id: str) -> dict:
    (found,) = [j for j in _b()["expected"]["journals"] if j["id"] == journal_id]
    return found


def _timesheet(world) -> Timesheet:
    return world.session.scalars(
        select(Timesheet).where(Timesheet.timesheet_number == _b()["inputs"]["timesheet"]["id"])
    ).one()


def _counts(world) -> tuple[int, int, int, int]:
    return tuple(
        world.session.scalar(select(func.count()).select_from(model))
        for model in (JournalHeader, JournalLine, LedgerEntry, AuditLog)
    )


def _line_view(line: dict) -> tuple:
    return (
        line["line"],
        line["account"],
        line["side"],
        line["currency_code"],
        line["transaction_amount_minor"],
        line["exchange_rate"],
        line["functional_amount_minor"],
    )


def _expected_view(line: dict) -> tuple:
    return (
        line["line"],
        line["account"],
        line["side"],
        line["txn_currency"],
        line["txn_amount_minor"],
        line["rate"],
        line["functional_amount_minor"],
    )


def _assert_view_matches(view: dict, expected: dict) -> None:
    assert view["status"] == "posted" == expected["status"].lower()
    assert view["gl_date"] == date.fromisoformat(expected["gl_date"])
    assert view["description"] == expected["description"]
    assert view["total_debit_minor"] == expected["totals"]["dr_functional_minor"]
    assert view["total_credit_minor"] == expected["totals"]["cr_functional_minor"]
    assert len(view["lines"]) == len(expected["lines"])
    for actual, bar in zip(view["lines"], expected["lines"], strict=True):
        label = f"{expected['id']} line {bar['line']}"
        assert _line_view(actual) == _expected_view(bar), label
        dims = bar["dimensions"]
        assert actual["project"] == dims.get("project"), label
        assert actual["counterparty_code"] == dims.get("contractor"), label
        assert (actual["counterparty_type"] == "contractor") == ("contractor" in dims), label
        assert actual["bank_ref"] == dims.get("bank_ref"), label


def test_every_expected_figure_is_asserted_from_the_view(recon):
    figures = _b()["expected"]["figures"]
    flow = timesheet_cost_flow(recon.session, _timesheet(recon).id)
    shown = flow["figures"]
    asserted = {
        "hours_submitted": centi(shown["hours_submitted"]) == centi(figures["hours_submitted"]),
        "hours_approved": centi(shown["hours_approved"]) == centi(figures["hours_approved"]),
        "hours_disputed": centi(shown["hours_disputed"]) == centi(figures["hours_disputed"]),
        "submitted_value_not_posted_minor": shown["submitted_value_not_posted_minor"]
        == figures["submitted_value_not_posted_minor"],
        "approved_hours_payable_minor": shown["approved_hours_payable_minor"]
        == figures["approved_hours_payable_minor"],
        "disputed_value_not_posted_minor": shown["disputed_value_not_posted_minor"]
        == figures["disputed_value_not_posted_minor"],
        "project_lct_subcontractor_cost_minor": shown["project_cost_from_timesheet_minor"]
        == figures["project_lct_subcontractor_cost_minor"],
        "amount_paid_minor": shown["amount_paid_minor"] == figures["amount_paid_minor"],
        "contractor_balance_after_payment_minor": shown["contractor_balance_after_payment_minor"]
        == figures["contractor_balance_after_payment_minor"],
        "timesheet_status": shown["timesheet_status"] == figures["timesheet_status"],
    }
    assert set(asserted) == set(figures), "every key of expected.figures must be asserted"
    assert len(figures) == 10
    assert asserted == dict.fromkeys(figures, True)
    # the same figures from the underlying parts of the view
    assert flow["values"]["approved_hours_payable_minor"] == figures["approved_hours_payable_minor"]
    assert flow["hours"]["disputed_centi"] == centi(figures["hours_disputed"])
    assert flow["timesheet"]["status_text"] == figures["timesheet_status"]


def test_inputs_hours_dispute_and_document_identifiers_come_from_the_bar(recon):
    inputs = _b()["inputs"]
    flow = timesheet_cost_flow(recon.session, _timesheet(recon).id)
    sheet = flow["timesheet"]
    assert sheet["number"] == inputs["timesheet"]["id"]
    assert sheet["assignment_number"] == inputs["assignment"]["id"]
    assert sheet["contractor_code"] == inputs["contractor"]["code"]
    assert sheet["hourly_rate_minor"] == inputs["rate"]["hourly_rate_minor"]
    assert sheet["currency_code"] == inputs["rate"]["currency"]
    assert sheet["period_start"] == date.fromisoformat(inputs["timesheet"]["period_start"])
    assert sheet["period_end"] == date.fromisoformat(inputs["timesheet"]["period_end"])
    assert sheet["submitted_date"] == date.fromisoformat(inputs["timesheet"]["submitted_date"])
    assert sheet["dispute_reason"] == inputs["dispute_reason"]
    assert flow["hours"]["submitted_centi"] == centi(inputs["hours_submitted"])
    assert flow["hours"]["approved_centi"] == centi(inputs["hours_approved"])
    assert flow["hours"]["disputed_centi"] == centi(inputs["hours_disputed"])
    assert flow["self_bill"]["number"] == inputs["payable_document"]["id"]
    assert flow["self_bill"]["invoice_date"] == date.fromisoformat(
        inputs["payable_document"]["date"]
    )
    assert flow["self_bill"]["status"] == "approved"
    assert flow["payment"]["number"] == inputs["payment"]["id"]
    assert flow["payment"]["payment_date"] == date.fromisoformat(inputs["payment"]["date"])
    assert flow["payment"]["currency_code"] == inputs["rate"]["currency"]


def test_b_j1_and_b_j2_every_line_is_re_read_and_linked_from_the_view(recon):
    flow = timesheet_cost_flow(recon.session, _timesheet(recon).id)
    for key, label in (("b_j1", "B-J1"), ("b_j2", "B-J2")):
        _assert_view_matches(flow[key], _journal(label))
        header = recon.session.get(JournalHeader, flow[key]["journal_id"])
        assert flow[key]["journal_number"] == header.journal_number
        assert_journal_matches_bar(recon, header, _journal(label))
    invoice = recon.session.scalars(select(SupplierInvoice)).all()
    (self_bill,) = [i for i in invoice if i.timesheet_id == _timesheet(recon).id]
    assert flow["self_bill"]["journal_id"] == flow["b_j1"]["journal_id"] == self_bill.journal_id
    (payment,) = recon.session.scalars(
        select(SupplierPayment).where(
            SupplierPayment.payment_number == _b()["inputs"]["payment"]["id"]
        )
    ).all()
    assert flow["payment"]["journal_id"] == flow["b_j2"]["journal_id"] == payment.journal_id
    assert flow["b_j1"]["source"] == "ap_invoice" and flow["b_j2"]["source"] == "ap_payment"


def test_the_project_actual_cost_line_is_the_day6_line_of_b_j1(recon):
    expected = _journal("B-J1")
    expected_project = expected["lines"][0]["dimensions"]["project"]
    flow = timesheet_cost_flow(recon.session, _timesheet(recon).id)
    actual = flow["project_actual"]
    assert actual["project_code"] == expected_project
    (line,) = actual["lines"]
    assert line["source"] == "ledger" and line["category"] == "subcontract"
    assert line["journal_id"] == flow["b_j1"]["journal_id"]
    assert line["journal_number"] == flow["b_j1"]["journal_number"]
    assert line["line_number"] == expected["lines"][0]["line"]
    assert line["account_code"] == expected["lines"][0]["account"]
    assert line["gl_date"] == date.fromisoformat(expected["gl_date"])
    assert line["amount_minor"] == expected["lines"][0]["functional_amount_minor"]
    assert actual["category"] == "subcontract"
    assert (
        actual["from_this_timesheet_minor"]
        == _b()["expected"]["figures"]["project_lct_subcontractor_cost_minor"]
    )
    # an explicit earlier as-at date leaves the self-bill out of the project's cost
    early = timesheet_cost_flow(recon.session, _timesheet(recon).id, date(2026, 10, 1))
    assert early["project_actual"]["lines"] == []
    assert early["reconciliation"]["reconciled"] is False


def test_reconciliation_hours_x_rate_self_bill_journal_project_cost_and_payment_agree(recon):
    inputs, figures = _b()["inputs"], _b()["expected"]["figures"]
    flow = timesheet_cost_flow(recon.session, _timesheet(recon).id)
    rec = flow["reconciliation"]
    approved = figures["approved_hours_payable_minor"]
    assert (
        rec["approved_hours_x_rate_minor"]
        == centi(inputs["hours_approved"]) * (inputs["rate"]["hourly_rate_minor"]) // 100
    )
    assert rec["approved_hours_x_rate_minor"] == approved
    assert rec["self_bill_total_minor"] == approved
    assert rec["journal_5200_line_minor"] == _journal("B-J1")["lines"][0]["functional_amount_minor"]
    assert (
        rec["project_actual_from_timesheet_minor"]
        == figures["project_lct_subcontractor_cost_minor"]
    )
    assert rec["amount_paid_minor"] == figures["amount_paid_minor"]
    assert len({rec[k] for k in rec if k.endswith("_minor") and k != "difference_minor"}) == 1
    assert rec["reconciled"] is True and rec["missing"] == [] and rec["difference_minor"] == 0


def test_disputed_hours_are_nowhere_in_the_books(recon):
    inputs, figures = _b()["inputs"], _b()["expected"]["figures"]
    code, project = (
        inputs["contractor"]["code"],
        _journal("B-J1")["lines"][0]["dimensions"]["project"],
    )
    disputed = figures["disputed_value_not_posted_minor"]
    flow = timesheet_cost_flow(recon.session, _timesheet(recon).id)
    # Sum of ledger 5200 (the project) and 2100 (the contractor) is the approved value only
    assert ledger_balance(recon, "5200", project=project) == figures["approved_hours_payable_minor"]
    assert (
        ledger_balance(recon, "2100", counterparty=code)
        == (figures["contractor_balance_after_payment_minor"])
    )
    credits = sum(
        e.credit_minor
        for e in recon.session.scalars(
            select(LedgerEntry).where(LedgerEntry.counterparty_code == code)
        )
    )
    assert credits == figures["approved_hours_payable_minor"] and credits != (
        figures["approved_hours_payable_minor"] + disputed
    )
    books = flow["disputed"]
    assert books["posted_5200_minor"] == figures["approved_hours_payable_minor"]
    assert books["posted_5200_over_approved_minor"] == 0
    assert books["payable_2100_over_approved_minor"] == 0
    assert books["paid_over_approved_minor"] == 0
    assert books["accrual_2150_entries"] == 0 and books["has_no_books_effect"] is True
    # no journal line anywhere carries the disputed value; one self-bill and one payment exist
    amounts = set(recon.session.scalars(select(JournalLine.functional_amount_minor)))
    assert disputed not in amounts and figures["submitted_value_not_posted_minor"] not in amounts
    invoices = recon.session.scalars(
        select(SupplierInvoice).where(SupplierInvoice.counterparty_code == code)
    ).all()
    payments = recon.session.scalars(
        select(SupplierPayment).where(SupplierPayment.counterparty_code == code)
    ).all()
    assert [i.total_minor for i in invoices] == [figures["approved_hours_payable_minor"]]
    assert [p.amount_minor for p in payments] == [figures["amount_paid_minor"]]


def test_the_disputed_value_is_a_contingent_liability_disclosed_and_not_provided(recon):
    inputs, figures = _b()["inputs"], _b()["expected"]["figures"]
    note = timesheet_cost_flow(recon.session, _timesheet(recon).id)["disputed"][
        "contingent_liability"
    ]
    md = BAR_MD.read_text(encoding="utf-8")
    amount = figures["disputed_value_not_posted_minor"]
    text = f"£{amount // 100:,}.{amount % 100:02d}"
    assert text in md  # the bar's own disclosure carries the same amount
    assert note["amount_minor"] == amount and note["dispute_reason"] == inputs["dispute_reason"]
    assert note["recognition"] == "disclosed_not_provided"
    for citation in re.findall(r"IAS 37\.\d+", note["statement"]):
        assert citation in md  # no citation that the bar does not make
    assert "IAS 37.86" in note["statement"] and "IAS 37.14" in note["statement"]
    assert text in note["statement"] and inputs["dispute_reason"] in note["statement"]
    assert "not provided" in note["statement"] and "no accrual and no payment" in note["statement"]
    assert note["hours_disputed"] == f"{centi(inputs['hours_disputed']) // 100}.00"


def test_the_view_posts_and_changes_nothing_and_the_journal_count_is_unchanged(recon):
    timesheet = _timesheet(recon)
    before_counts = _counts(recon)
    first = timesheet_cost_flow(recon.session, timesheet.id)
    assert not recon.session.new and not recon.session.dirty and not recon.session.deleted
    second = timesheet_cost_flow(recon.session, timesheet.id)
    third = timesheet_cost_flow(recon.session, timesheet.id, date(2026, 12, 31))
    assert _counts(recon) == before_counts  # no journal, line, ledger entry or audit row
    assert not recon.session.new and not recon.session.dirty
    assert first == second
    count = first["journals_referencing"]["count"]
    assert (
        count == third["journals_referencing"]["count"] == second["journals_referencing"]["count"]
    )
    # exactly the self-bill's and the payment's journals reference this timesheet / self-bill
    assert first["journals_referencing"]["journal_ids"] == sorted(
        [first["b_j1"]["journal_id"], first["b_j2"]["journal_id"]]
    )
    assert count == 2
    recon.session.rollback()
    assert _counts(recon) == before_counts


def test_a_timesheet_with_no_self_bill_shows_its_hours_and_posts_nothing(ap):
    timesheet = ap_world.make_contractor_timesheet(ap)
    figures = _b()["expected"]["figures"]
    before = _counts(ap)
    flow = timesheet_cost_flow(ap.session, timesheet.id)
    assert _counts(ap) == before
    assert flow["self_bill"] is None and flow["b_j1"] is None and flow["b_j2"] is None
    assert flow["payment"] is None and flow["project_actual"]["lines"] == []
    assert flow["values"]["approved_hours_payable_minor"] == figures["approved_hours_payable_minor"]
    assert (
        flow["values"]["disputed_value_not_posted_minor"]
        == figures["disputed_value_not_posted_minor"]
    )
    assert flow["figures"]["timesheet_status"] == figures["timesheet_status"]
    assert flow["figures"]["amount_paid_minor"] == 0
    assert flow["figures"]["contractor_balance_after_payment_minor"] is None
    rec = flow["reconciliation"]
    assert rec["reconciled"] is False and "self_bill_total_minor" in rec["missing"]
    assert (
        flow["disputed"]["contingent_liability"]["amount_minor"]
        == (figures["disputed_value_not_posted_minor"])
    )
    assert flow["journals_referencing"]["count"] == 0


def test_an_unknown_timesheet_is_a_404_document_error(ap):
    with pytest.raises(DocumentError) as raised:
        timesheet_cost_flow(ap.session, 10**6)
    assert raised.value.code == "not_found" and raised.value.http_status == 404
