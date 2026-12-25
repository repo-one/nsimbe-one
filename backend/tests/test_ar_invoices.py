"""Day 3 P3: customer invoices, retention, workflow, SoD, periods and audit rows."""

from datetime import date

import ar_world
import pytest
from ar_world import ledger_balance
from gl_world import set_period_status
from sqlalchemy import select

from app.engines.ar import (
    approve_customer_invoice,
    calculate_retention,
    cancel_customer_invoice,
    create_customer,
    create_customer_invoice_draft,
    reject_customer_invoice,
    submit_customer_invoice,
    update_customer,
    update_customer_invoice_draft,
)
from app.engines.errors import DocumentError
from app.models import AuditLog, CustomerInvoice, CustomerInvoiceLine

aw = ar_world.aw
world = ar_world.world
world_template = ar_world.world_template

PREPARER, APPROVER = "emma.whitfield", "james.holloway"


def _data(aw, **override):
    data = {
        "company_id": aw.mcuk,
        "customer_code": "CUS-UK-TEST",
        "invoice_date": "2026-10-12",
        "project_code": "TIU",
        "lines": [{"description": "Works", "project_code": "TIU", "amount_minor": 100_000}],
    }
    data.update(override)
    return data


def _draft(aw, **override):
    invoice = create_customer_invoice_draft(aw.session, aw.uid(PREPARER), _data(aw, **override))
    aw.session.commit()
    return invoice


def _error(call) -> DocumentError:
    with pytest.raises(DocumentError) as info:
        call()
    return info.value


def test_retention_is_half_up_of_gross_times_rate():
    assert calculate_retention(33_333, "5") == 1_667  # 1666.65 rounds up
    assert calculate_retention(10_010, "5") == 501  # 500.5 rounds up (HALF_UP)
    assert calculate_retention(50_000_000, "5.00") == 2_500_000
    assert calculate_retention(100, "0") == 0
    assert calculate_retention(1_000, "20") == 200
    assert calculate_retention(33_333, "2.5") == 833  # 833.325


@pytest.mark.parametrize("rate", ["20.01", "-1", "5.555", "abc", "", "5.", ".5", 5.0, True])
def test_retention_rate_outside_0_to_20_or_over_two_dp_is_refused(rate):
    assert _error(lambda: calculate_retention(1_000, rate)).code == "invalid_retention_rate"


def test_invoice_amounts_and_number_and_due_date_default(aw):
    invoice = _draft(
        aw,
        retention_rate="5",
        lines=[{"description": "A", "project_code": "TIU", "amount_minor": 33_333}],
    )
    assert invoice.invoice_number == "INV-UK-0001"
    assert invoice.retention_minor == 1_667
    assert invoice.amount_due_minor == 33_333 - 1_667 == 31_666
    assert invoice.due_date == date(2026, 11, 11)  # 2026-10-12 + 30 days
    second = _draft(aw, invoice_date="2026-10-13")
    assert second.invoice_number == "INV-UK-0002"
    custom = _draft(aw, number="INV-UK-0100")
    assert _draft(aw).invoice_number == "INV-UK-0101"
    assert custom.invoice_number == "INV-UK-0100"


def test_number_must_match_format_and_be_unused(aw):
    assert _error(lambda: _draft(aw, number="INV-UK-12")).code == "invalid_number"
    _draft(aw, number="INV-UK-0005")
    assert _error(lambda: _draft(aw, number="INV-UK-0005")).code == "number_in_use"


def test_retention_without_a_header_project_is_refused(aw):
    error = _error(lambda: _draft(aw, project_code=None, retention_rate="5"))
    assert error.code == "retention_needs_project"
    assert _draft(aw, project_code=None, retention_rate="0").retention_minor == 0


def test_validation_refusals(aw):
    assert _error(lambda: _draft(aw, customer_code="CUS-UK-NOPE")).code == "unknown_customer"
    assert _error(lambda: _draft(aw, lines=[])).code == "invalid_lines"
    bad_line = [{"description": "x", "project_code": "TIU", "amount_minor": 0}]
    assert _error(lambda: _draft(aw, lines=bad_line)).code == "invalid_amount"
    no_project = [{"description": "x", "amount_minor": 5}]
    assert _error(lambda: _draft(aw, lines=no_project)).code == "unknown_project"
    assert _error(lambda: _draft(aw, due_date="2026-10-01")).code == "invalid_due_date"
    assert _error(lambda: _draft(aw, invoice_date="12/10/2026")).code == "invalid_date"
    assert _error(lambda: _draft(aw, retention_rate="21")).code == "invalid_retention_rate"


def test_foreign_currency_invoice_needs_a_rate_for_the_exact_date(aw):
    ar_world.add_eur_customer(aw)
    ok = _draft(aw, customer_code="CUS-DE-EURO", invoice_date="2026-10-05")
    assert ok.currency_code == "EUR" and ok.exchange_rate == "0.8650"
    assert ok.functional_gross_minor == 86_500
    error = _error(lambda: _draft(aw, customer_code="CUS-DE-EURO", invoice_date="2026-10-06"))
    assert error.code == "rate_not_found"


def test_update_replaces_lines_and_only_drafts_can_be_updated(aw):
    invoice = _draft(aw)
    update_customer_invoice_draft(
        aw.session,
        aw.uid(PREPARER),
        invoice.id,
        _data(
            aw,
            retention_rate="10",
            lines=[
                {"description": "A", "project_code": "TIU", "amount_minor": 70_000},
                {"description": "B", "project_code": "LCT", "amount_minor": 30_000},
            ],
        ),
    )
    aw.session.commit()
    lines = list(aw.session.scalars(select(CustomerInvoiceLine)))
    assert len(lines) == 2 and invoice.gross_minor == 100_000 and invoice.retention_minor == 10_000
    submit_customer_invoice(aw.session, aw.uid(PREPARER), invoice.id)
    error = _error(
        lambda: update_customer_invoice_draft(aw.session, aw.uid(PREPARER), invoice.id, _data(aw))
    )
    assert error.code == "invalid_status" and error.http_status == 409


def test_multi_line_invoice_journal_has_one_credit_per_line_and_balances(aw):
    invoice = _draft(
        aw,
        retention_rate="5",
        lines=[
            {"description": "A", "project_code": "TIU", "amount_minor": 70_000},
            {"description": "B", "project_code": "LCT", "amount_minor": 30_000},
        ],
    )
    submit_customer_invoice(aw.session, aw.uid(PREPARER), invoice.id)
    approve_customer_invoice(aw.session, aw.uid(APPROVER), invoice.id)
    lines = ar_world.journal_lines(aw.session, invoice.journal_id)
    assert [(line.side, line.transaction_amount_minor) for line in lines] == [
        ("Dr", 95_000),
        ("Dr", 5_000),
        ("Cr", 70_000),
        ("Cr", 30_000),
    ]
    assert ledger_balance(aw.session, aw.mcuk, "4000", project="LCT") == -30_000


def test_approver_must_differ_from_preparer(aw):
    invoice = _draft(aw)
    submit_customer_invoice(aw.session, aw.uid(PREPARER), invoice.id)
    error = _error(lambda: approve_customer_invoice(aw.session, aw.uid(PREPARER), invoice.id))
    assert error.code == "segregation_of_duties" and error.http_status == 403
    assert invoice.status == "pending_approval" and invoice.journal_id is None


def test_status_rules_reject_and_cancel(aw):
    invoice = _draft(aw)
    prep, appr = aw.uid(PREPARER), aw.uid(APPROVER)
    assert _error(lambda: approve_customer_invoice(aw.session, appr, invoice.id)).code == (
        "invalid_status"
    )
    submit_customer_invoice(aw.session, prep, invoice.id)
    assert _error(lambda: submit_customer_invoice(aw.session, prep, invoice.id)).http_status == 409
    assert _error(lambda: reject_customer_invoice(aw.session, appr, invoice.id, "no")).code == (
        "invalid_text"
    )
    reject_customer_invoice(aw.session, appr, invoice.id, "Wrong application number")
    assert invoice.status == "rejected" and invoice.rejection_reason
    cancel_customer_invoice(aw.session, prep, invoice.id)
    assert invoice.status == "cancelled"
    approved = _draft(aw)
    submit_customer_invoice(aw.session, prep, approved.id)
    approve_customer_invoice(aw.session, appr, approved.id)
    assert _error(lambda: cancel_customer_invoice(aw.session, prep, approved.id)).code == (
        "invalid_status"
    )
    assert _error(lambda: approve_customer_invoice(aw.session, appr, 9999)).code == "not_found"


def test_closed_period_refuses_submit_and_approve_and_leaves_the_document_unchanged(aw):
    invoice = _draft(aw)
    set_period_status(aw.world, "MCUK", "Oct 2026", "closed")
    error = _error(lambda: submit_customer_invoice(aw.session, aw.uid(PREPARER), invoice.id))
    assert error.code == "period_not_open" and error.http_status == 409
    assert invoice.status == "draft"
    set_period_status(aw.world, "MCUK", "Oct 2026", "open")
    submit_customer_invoice(aw.session, aw.uid(PREPARER), invoice.id)
    set_period_status(aw.world, "MCUK", "Oct 2026", "closed")
    error = _error(lambda: approve_customer_invoice(aw.session, aw.uid(APPROVER), invoice.id))
    assert error.code == "period_not_open"
    assert invoice.status == "pending_approval" and invoice.journal_id is None
    assert ledger_balance(aw.session, aw.mcuk, "1100") == 0


def test_audit_rows_for_every_step(aw):
    invoice = _draft(aw)
    prep, appr = aw.uid(PREPARER), aw.uid(APPROVER)
    update_customer_invoice_draft(aw.session, prep, invoice.id, _data(aw))
    submit_customer_invoice(aw.session, prep, invoice.id)
    reject_customer_invoice(aw.session, appr, invoice.id, "Not agreed with client")
    cancel_customer_invoice(aw.session, prep, invoice.id)
    rows = list(
        aw.session.scalars(
            select(AuditLog).where(AuditLog.entity_type == "customer_invoice").order_by(AuditLog.id)
        )
    )
    assert [row.action for row in rows] == [
        "customer_invoice.created",
        "customer_invoice.updated",
        "customer_invoice.submitted",
        "customer_invoice.rejected",
        "customer_invoice.cancelled",
    ]
    assert {row.entity_id for row in rows} == {str(invoice.id)}
    assert rows[0].actor_user_id == prep and rows[3].actor_user_id == appr
    assert all(row.company_id == aw.mcuk for row in rows)


def test_customer_master_data(aw):
    session, user = aw.session, aw.uid(PREPARER)
    customer = create_customer(
        session,
        user,
        {
            "company_id": aw.mcuk,
            "code": "CUS-UK-NEWCO",
            "name": "Newco Ltd",
            "country_code": "GB",
            "currency_code": "GBP",
            "payment_terms_days": 45,
            "credit_limit_minor": 0,
        },
    )
    assert customer.credit_limit_minor == 0
    base = {"company_id": aw.mcuk, "name": "X", "country_code": "GB", "currency_code": "GBP"}
    for patch, code in (
        ({"code": "SUP-UK-NEWCO"}, "invalid_party_code"),
        ({"code": "CUS-UK-NEWCO"}, "code_in_use"),
        ({"code": "CUS-UK-OTHER", "name": "Newco Ltd"}, "name_in_use"),
        ({"code": "CUS-UK-OTHER", "currency_code": "ZZZ"}, "unknown_currency"),
        ({"code": "CUS-UK-OTHER", "credit_limit_minor": -1}, "invalid_amount"),
        ({"code": "CUS-UK-OTHER", "payment_terms_days": 181}, "invalid_number_value"),
    ):
        data = {**base, "payment_terms_days": 30, **patch}
        assert _error(lambda data=data: create_customer(session, user, data)).code == code
    update_customer(session, user, customer.id, {"payment_terms_days": 60, "is_active": False})
    assert customer.payment_terms_days == 60 and customer.is_active is False
    assert _error(
        lambda: update_customer(session, user, customer.id, {"code": "CUS-UK-X1"})
    ).code == ("code_immutable")
    inactive = _error(lambda: _draft(aw, customer_code="CUS-UK-NEWCO"))
    assert inactive.code == "customer_inactive"
    actions = [
        row.action
        for row in session.scalars(select(AuditLog).where(AuditLog.entity_type == "customer"))
    ]
    assert actions == ["customer.created", "customer.updated"]
    assert session.scalars(select(CustomerInvoice)).first() is None


def test_only_the_preparer_can_update_a_draft_invoice(aw):
    invoice = _draft(aw)
    error = _error(
        lambda: update_customer_invoice_draft(
            aw.session, aw.uid("sophie.hartley"), invoice.id, _data(aw)
        )
    )
    assert error.code == "forbidden" and error.http_status == 403
