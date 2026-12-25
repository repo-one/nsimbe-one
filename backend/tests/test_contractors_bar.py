"""Day 3 P3: bar scenario B, contractor half, at engine level, from scenario-B.yaml.

The timesheet, its approval with the disputed week, and the self-bill for approved hours only; then
(AP engine) approval of the self-bill and B-J1. The payment B-J2 runs through the AP payment batch
functions when they exist. `bank_ref` (Day 4) is not asserted.
"""

import re
from datetime import date, timedelta

import ar_world
import pytest
from ar_world import assert_journal_matches_bar, centi, ledger_balance, scenario
from sqlalchemy import select

from app.engines.contractors import (
    approve_timesheet,
    calculate_approved_payable,
    create_assignment,
    create_self_bill,
    record_timesheet,
)
from app.models import AuditLog, JournalHeader, SupplierInvoice, TimesheetLine

aw = ar_world.aw
world = ar_world.world
world_template = ar_world.world_template

RECORDER, APPROVER, PREPARER, INV_APPROVER = (
    "hannah.doyle",
    "michael.brennan",
    "sophie.hartley",
    "james.holloway",
)


def _expected(b: dict, journal_id: str) -> dict:
    (journal,) = [j for j in b["expected"]["journals"] if j["id"] == journal_id]
    return journal


def _setup(aw):
    """Assignment, recorded timesheet and its approval, all from the YAML."""
    b = scenario("B")
    inputs = b["inputs"]
    session = aw.session
    project = _expected(b, "B-J1")["lines"][0]["dimensions"]["project"]
    assignment = create_assignment(
        session,
        aw.uid("priya.shah"),
        {
            "company_id": aw.mcuk,
            "assignment_number": inputs["assignment"]["id"],
            "contractor_code": inputs["contractor"]["code"],
            "project_code": project,
            "description": inputs["assignment"]["description"],
            "start_date": inputs["assignment"]["start_date"],
            "end_date": inputs["assignment"]["end_date"],
            "hourly_rate_minor": inputs["rate"]["hourly_rate_minor"],
            "currency_code": inputs["rate"]["currency"],
            "approver_user_id": aw.uid(APPROVER),
        },
    )
    weeks = inputs["timesheet"]["weeks"]
    per_week = centi(inputs["hours_submitted"]) // weeks
    start = date.fromisoformat(inputs["timesheet"]["period_start"])
    timesheet = record_timesheet(
        session,
        aw.uid(RECORDER),
        {
            "assignment_id": assignment.id,
            "period_start": inputs["timesheet"]["period_start"],
            "period_end": inputs["timesheet"]["period_end"],
            "submitted_date": inputs["timesheet"]["submitted_date"],
            "number": inputs["timesheet"]["id"],
            "lines": [
                {"week_start": start + timedelta(days=7 * n), "hours_centi": per_week}
                for n in range(weeks)
            ],
        },
    )
    session.commit()
    return b, inputs, assignment, timesheet, per_week


def _approve(aw, b, inputs, timesheet, per_week):
    reason = inputs["dispute_reason"]
    disputed_week = date.fromisoformat(re.search(r"\d{4}-\d{2}-\d{2}", reason).group())
    approved_total = centi(inputs["hours_approved"])
    disputed_total = centi(inputs["hours_disputed"])
    lines = list(
        aw.session.scalars(
            select(TimesheetLine)
            .where(TimesheetLine.timesheet_id == timesheet.id)
            .order_by(TimesheetLine.week_start)
        )
    )
    decided = [
        {
            "line_id": line.id,
            "hours_approved_centi": per_week - disputed_total
            if line.week_start == disputed_week
            else per_week,
        }
        for line in lines
    ]
    assert sum(item["hours_approved_centi"] for item in decided) == approved_total
    approve_timesheet(aw.session, aw.uid(APPROVER), timesheet.id, decided, reason)
    aw.session.commit()


def test_scenario_b_timesheet_hours_status_and_values(aw):
    b, inputs, assignment, timesheet, per_week = _setup(aw)
    figures = b["expected"]["figures"]
    assert timesheet.timesheet_number == inputs["timesheet"]["id"]
    assert timesheet.status == "submitted"
    assert timesheet.hours_submitted_centi == centi(figures["hours_submitted"])
    _approve(aw, b, inputs, timesheet, per_week)
    assert timesheet.status == "partially_approved"
    assert timesheet.hours_approved_centi == centi(figures["hours_approved"])
    assert timesheet.hours_disputed_centi == centi(figures["hours_disputed"])
    assert timesheet.dispute_reason == inputs["dispute_reason"]
    assert timesheet.approved_by_user_id == aw.uid(APPROVER)
    payable = calculate_approved_payable(timesheet)
    assert payable.submitted_value_minor == figures["submitted_value_not_posted_minor"]
    assert payable.approved_payable_minor == figures["approved_hours_payable_minor"]
    assert payable.disputed_value_minor == figures["disputed_value_not_posted_minor"]
    assert ledger_balance(aw.session, aw.mcuk, "5200") == 0  # nothing posted by the timesheet
    actions = [
        row.action
        for row in aw.session.scalars(
            select(AuditLog).where(AuditLog.entity_type == "timesheet").order_by(AuditLog.id)
        )
    ]
    assert actions == ["timesheet.created", "timesheet.approved"]


def test_scenario_b_self_bill_is_for_approved_hours_only_and_posts_b_j1(aw):
    b, inputs, assignment, timesheet, per_week = _setup(aw)
    _approve(aw, b, inputs, timesheet, per_week)
    figures = b["expected"]["figures"]
    session = aw.session
    document = inputs["payable_document"]
    invoice = create_self_bill(session, aw.uid(PREPARER), timesheet.id, document["date"])
    session.commit()
    assert invoice.supplier_invoice_number == document["id"]
    assert invoice.invoice_type == "self_billed" and invoice.timesheet_id == timesheet.id
    assert invoice.counterparty_code == inputs["contractor"]["code"]
    assert invoice.total_minor == figures["approved_hours_payable_minor"]
    assert invoice.invoice_date == date.fromisoformat(document["date"])
    assert invoice.status == "draft" and invoice.prepared_by_user_id == aw.uid(PREPARER)

    approve_invoice = pytest.importorskip("app.engines.ap.invoices").approve_invoice
    submit_invoice = pytest.importorskip("app.engines.ap.invoices").submit_invoice
    submit_invoice(session, aw.uid(PREPARER), invoice.id)
    approve_invoice(session, aw.uid(INV_APPROVER), invoice.id)
    session.commit()
    journal = session.get(JournalHeader, invoice.journal_id)
    assert journal.description == _expected(b, "B-J1")["description"]
    assert journal.source == "ap_invoice" and journal.source_reference == document["id"]
    assert_journal_matches_bar(session, journal, _expected(b, "B-J1"))
    code = inputs["contractor"]["code"]
    assert (
        ledger_balance(session, aw.mcuk, "5200", project="LCT")
        == (figures["project_lct_subcontractor_cost_minor"])
    )
    assert (
        ledger_balance(session, aw.mcuk, "2100", counterparty=code)
        == -(figures["approved_hours_payable_minor"])
    )
    # the 20 disputed hours (value 125000) are nowhere in the ledger
    assert ledger_balance(session, aw.mcuk, "5200") == figures["approved_hours_payable_minor"]
    assert session.scalars(select(SupplierInvoice)).all() == [invoice]


def test_scenario_b_payment_through_the_ap_batch_functions_posts_b_j2(aw):
    from app.engines.ap import payments
    from app.engines.ap.invoices import approve_invoice, submit_invoice

    b, inputs, assignment, timesheet, per_week = _setup(aw)
    _approve(aw, b, inputs, timesheet, per_week)
    session = aw.session
    figures = b["expected"]["figures"]
    invoice = create_self_bill(
        session, aw.uid(PREPARER), timesheet.id, inputs["payable_document"]["date"]
    )
    submit_invoice(session, aw.uid(PREPARER), invoice.id)
    approve_invoice(session, aw.uid(INV_APPROVER), invoice.id)
    pay = inputs["payment"]
    batch = payments.create_payment_batch(
        session,
        aw.uid(PREPARER),
        aw.mcuk,
        date.fromisoformat(pay["date"]),
        pay["from_account"],
        [
            {
                "counterparty_code": inputs["contractor"]["code"],
                "payment_number": pay["id"],
                "invoice_ids": [invoice.id],
            }
        ],
    )
    payments.submit_payment_batch(session, aw.uid(PREPARER), batch.id)
    payments.approve_payment_batch(session, aw.uid("richard.ashworth"), batch.id)
    payments.release_payment_batch(session, aw.uid("oliver.grant"), batch.id)
    session.commit()
    (payment,) = payments.batch_payments(session, batch.id)
    assert payment.payment_number == pay["id"]
    assert payment.amount_minor == figures["amount_paid_minor"]
    journal = session.get(JournalHeader, payment.journal_id)
    assert journal.description == _expected(b, "B-J2")["description"]
    assert_journal_matches_bar(session, journal, _expected(b, "B-J2"))
    code = inputs["contractor"]["code"]
    assert (
        ledger_balance(session, aw.mcuk, "2100", counterparty=code)
        == (figures["contractor_balance_after_payment_minor"])
    )
    assert (
        ledger_balance(session, aw.mcuk, "5200", project="LCT")
        == (figures["project_lct_subcontractor_cost_minor"])
    )
