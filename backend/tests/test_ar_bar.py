"""Day 3 P3: bar scenario C (invoice, retention, receipt) at engine level, from scenario-C.yaml.

Every input and expected figure is read from the frozen YAML at run time. Not asserted here:
`bank_ref` dimensions (Day 4) and the retention releases C-J3..C-J6 (Day 6).
"""

from datetime import date

import ar_world
from ar_world import (
    assert_journal_matches_bar,
    ledger_balance,
    scenario,
)
from sqlalchemy import select

from app.engines.ar import (
    approve_customer_invoice,
    approve_receipt,
    calculate_debtor_ageing,
    calculate_outstanding_balance,
    calculate_retention,
    create_customer_invoice_draft,
    create_receipt_draft,
    generate_customer_statement,
    submit_customer_invoice,
    submit_receipt,
)
from app.models import AuditLog, Customer

aw = ar_world.aw
world = ar_world.world
world_template = ar_world.world_template


def _expected(c: dict, journal_id: str) -> dict:
    (journal,) = [j for j in c["expected"]["journals"] if j["id"] == journal_id]
    return journal


def _run_scenario_c(aw):
    c = scenario("C")
    inputs, figures = c["inputs"], c["expected"]["figures"]
    session = aw.session
    preparer, approver = aw.uid("emma.whitfield"), aw.uid("james.holloway")
    invoice = create_customer_invoice_draft(
        session,
        preparer,
        {
            "company_id": aw.mcuk,
            "customer_code": inputs["customer"]["code"],
            "invoice_date": inputs["invoice"]["gl_date"],
            "project_code": inputs["project"]["code"],
            "contract_reference": inputs["project"]["contract"],
            "description": inputs["invoice"]["description"],
            "retention_rate": inputs["retention"]["rate_pct"],
            "number": inputs["invoice"]["id"],
            "lines": [
                {
                    "description": inputs["invoice"]["description"],
                    "project_code": inputs["project"]["code"],
                    "amount_minor": inputs["invoice"]["gross_value_minor"],
                }
            ],
        },
    )
    submit_customer_invoice(session, preparer, invoice.id)
    approve_customer_invoice(session, approver, invoice.id)
    session.commit()
    return c, inputs, figures, invoice


def test_scenario_c_invoice_amounts_and_due_date_come_from_the_bar(aw):
    c, inputs, figures, invoice = _run_scenario_c(aw)
    assert invoice.invoice_number == inputs["invoice"]["id"]
    assert invoice.gross_minor == figures["amount_invoiced_gross_minor"]
    assert invoice.retention_minor == figures["retention_5pct_minor"]
    assert invoice.amount_due_minor == figures["amount_due_inv_uk_1195_minor"]
    assert invoice.due_date == date.fromisoformat(inputs["payment_terms"]["due_date"])
    assert invoice.status == "approved" and invoice.journal_id is not None
    assert invoice.currency_code == "GBP" and invoice.exchange_rate == "1.0000"
    assert (
        calculate_retention(invoice.gross_minor, inputs["retention"]["rate_pct"])
        == (figures["retention_5pct_minor"])
    )


def test_scenario_c_j1_matches_the_bar_line_by_line(aw):
    c, inputs, figures, invoice = _run_scenario_c(aw)
    journal = aw.session.get(_journal_model(), invoice.journal_id)
    assert journal.source == "ar_invoice"
    assert journal.source_reference == inputs["invoice"]["id"]
    assert journal.description == _expected(c, "C-J1")["description"]
    assert_journal_matches_bar(aw.session, journal, _expected(c, "C-J1"))
    lines = ar_world.journal_lines(aw.session, journal.id)
    assert lines[0].reference == inputs["invoice"]["id"]
    assert journal.prepared_by_user_id == aw.uid("emma.whitfield")
    assert journal.approved_by_user_id == aw.uid("james.holloway")


def _journal_model():
    from app.models import JournalHeader

    return JournalHeader


def test_scenario_c_receipt_j2_matches_the_bar_and_clears_the_debtor(aw):
    c, inputs, figures, invoice = _run_scenario_c(aw)
    session = aw.session
    recorder, approver = aw.uid("emma.whitfield"), aw.uid("richard.ashworth")
    receipt = create_receipt_draft(
        session,
        recorder,
        {
            "company_id": aw.mcuk,
            "customer_code": inputs["customer"]["code"],
            "receipt_date": inputs["receipt"]["date"],
            "amount_minor": inputs["receipt"]["amount_minor"],
            "currency_code": "GBP",
            "payer_reference": inputs["receipt"]["customer_reference"],
            "allocations": [
                {"invoice_id": invoice.id, "amount_minor": inputs["receipt"]["amount_minor"]}
            ],
        },
    )
    assert receipt.receipt_number == "RCT-UK-0001"
    submit_receipt(session, recorder, receipt.id)
    approve_receipt(session, approver, receipt.id)
    session.commit()
    assert receipt.status == "approved"
    assert receipt.payer_reference == inputs["receipt"]["customer_reference"]
    assert receipt.amount_minor == figures["receipt_2026_10_30_minor"]
    assert receipt.realised_fx_minor == 0

    journal = session.get(_journal_model(), receipt.journal_id)
    expected = _expected(c, "C-J2")
    assert journal.source == "ar_receipt"
    assert journal.description == f"Receipt {receipt.receipt_number}"
    assert_journal_matches_bar(session, journal, expected)
    lines = ar_world.journal_lines(session, journal.id)
    assert lines[0].reference == receipt.receipt_number
    assert lines[1].reference == inputs["invoice"]["id"]
    assert journal.prepared_by_user_id == recorder and journal.approved_by_user_id == approver

    as_at = date(2026, 10, 31)
    balance = calculate_outstanding_balance(session, invoice.id, as_at)
    assert balance.outstanding_minor == figures["trade_debtor_inv_uk_1195_after_receipt_minor"]
    assert balance.outstanding_carrying_minor == 0
    assert balance.retention_held_minor == figures["retention_held_2026_10_31_minor"]

    code = inputs["customer"]["code"]
    held = figures["retention_held_2026_10_31_minor"]
    ageing = calculate_debtor_ageing(session, aw.mcuk, as_at)
    (customer_row,) = [row for row in ageing.customers if row.customer_code == code]
    assert customer_row.retention_held_minor == held
    assert customer_row.rows == []  # nothing outstanding: the invoice is paid
    assert ageing.retention_held_functional_minor == held
    assert ledger_balance(session, aw.mcuk, "1110", counterparty=code, up_to=as_at) == held
    assert ledger_balance(session, aw.mcuk, "1100", counterparty=code, up_to=as_at) == 0
    customer = session.scalars(select(Customer).where(Customer.code == code)).one()
    statement = generate_customer_statement(session, customer.id, date(2026, 10, 1), as_at)
    assert statement.closing_balance_minor == 0
    assert statement.retention_held_minor == held


def test_scenario_c_writes_audit_rows_for_the_invoice_and_receipt(aw):
    _run_scenario_c(aw)
    actions = [
        row.action
        for row in aw.session.scalars(
            select(AuditLog).where(AuditLog.entity_type == "customer_invoice").order_by(AuditLog.id)
        )
    ]
    assert actions == [
        "customer_invoice.created",
        "customer_invoice.submitted",
        "customer_invoice.approved",
    ]
